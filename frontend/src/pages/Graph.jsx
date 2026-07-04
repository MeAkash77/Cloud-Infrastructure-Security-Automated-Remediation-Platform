import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Network } from 'vis-network';
import { DataSet } from 'vis-data';
import { fetchGraphNodes, fetchGraphSchema, runGraphQuery } from '../api/client';
import { ZoomIn, ZoomOut, Maximize2, X, Terminal, Database, Menu, Route, ChevronDown, ChevronUp, Info } from 'lucide-react';
import PredefinedQueries from '../components/PredefinedQueries';
import PathFinder from '../components/PathFinder';

/* Node color map — matches the Python viz.py palette.
   Uses inline styles to avoid Tailwind dynamic class purging. */
const NODE_COLORS = {
  Account: '#95a5a6',
  IAMUser: '#3498db',
  IAMRole: '#e67e22',
  IAMPolicy: '#9b59b6',
  EC2Instance: '#2ecc71',
  SecurityGroup: '#f1c40f',
  S3Bucket: '#1abc9c',
  Secret: '#e91e63',
  Internet: '#e74c3c',
};

function getNodeId(node) {
  if (!node) return '{}';
  if (node.id) return node.id;
  const p = node.properties || node;
  return p.arn || p.instanceId || p.groupId || p.bucketName || p.secretId || p.cidr || p.accountId || JSON.stringify(p);
}

function getNodeLabel(node) {
  if (node?.display) return node.display;
  const p = node.properties || node;
  return p.roleName || p.userName || p.policyName || p.name || p.groupName || p.bucketName || p.instanceId || p.cidr || p.accountId || '?';
}

/**
 * Build vis-network nodes and edges from the backend graph API response.
 */
function buildGraphData(data) {
  const nodeMap = new Map();
  (data.nodes || []).forEach((node) => {
    const id = getNodeId(node);
    if (!nodeMap.has(id)) {
      const label = (node.labels || [])[0] || 'Unknown';
      nodeMap.set(id, {
        id,
        label: getNodeLabel(node),
        group: label,
        color: NODE_COLORS[label] || '#666',
        font: { color: '#e2e8f0', size: 11 },
        _raw: node,
      });
    }
  });

  const edgeSet = [];
  const seenEdges = new Set();
  (data.edges || []).forEach((edge) => {
    // Support both API edge formats:
    // 1) /api/graph/nodes -> {source,target,relationship,...}
    // 2) NL2Cypher graph_data -> {startNode,endNode,type,...}
    const srcId = edge.startNode || getNodeId({ ...(edge.source || {}), labels: edge.source_labels });
    const tgtId = edge.endNode || getNodeId({ ...(edge.target || {}), labels: edge.target_labels });
    const relType = edge.relationship || edge.type || 'RELATED_TO';
    const key = `${srcId}-${relType}-${tgtId}`;
    if (!seenEdges.has(key) && nodeMap.has(srcId) && nodeMap.has(tgtId)) {
      seenEdges.add(key);
      edgeSet.push({
        from: srcId, to: tgtId,
        label: relType,
        arrows: 'to',
        color: { color: '#4a5568', hover: '#718096' },
        font: { color: '#718096', size: 9, strokeWidth: 0 },
      });
    }
  });

  return { nodes: [...nodeMap.values()], edges: edgeSet };
}

/**
 * Build vis-network nodes & edges directly from NL2Cypher result rows.
 * Each row may contain Neo4j node/relationship objects or plain property maps.
 */
function buildGraphFromRows(rows) {
  const nodeMap = new Map();
  const edgeSet = [];
  const seenEdges = new Set();

  const addNode = (node) => {
    if (!node || typeof node !== 'object') return;
    const id = node.id || node.elementId || getNodeId({ properties: node.properties || node });
    if (nodeMap.has(id)) return;
    const labels = node.labels || node._labels || [];
    const label = labels[0] || 'Unknown';
    const props = node.properties || node;
    nodeMap.set(id, {
      id,
      label: getNodeLabel({ display: node.display, properties: props }),
      group: label,
      color: NODE_COLORS[label] || '#666',
      font: { color: '#e2e8f0', size: 11 },
      _raw: { labels, properties: props },
    });
  };

  const addEdge = (edge) => {
    if (!edge || typeof edge !== 'object') return;
    const from = edge.startNode || edge.from;
    const to = edge.endNode || edge.to;
    if (!from || !to) return;
    const relType = edge.type || edge.relationship || 'RELATED_TO';
    const key = `${from}-${relType}-${to}`;
    if (seenEdges.has(key) || !nodeMap.has(from) || !nodeMap.has(to)) return;
    seenEdges.add(key);
    edgeSet.push({
      from,
      to,
      label: relType,
      arrows: 'to',
      color: { color: '#4a5568', hover: '#718096' },
      font: { color: '#718096', size: 9, strokeWidth: 0 },
    });
  };

  rows.forEach((row) => {
    Object.values(row).forEach((val) => {
      if (!val || typeof val !== 'object') return;

      // Path payload emitted by /api/graph/query for RETURN p queries.
      if (val._path && Array.isArray(val._path.nodes) && Array.isArray(val._path.edges)) {
        val._path.nodes.forEach(addNode);
        val._path.edges.forEach(addEdge);
        return;
      }

      // Legacy auto-encoded path payload fallback.
      if (Array.isArray(val._nodes) && Array.isArray(val._relationships)) {
        const legacyNodes = val._nodes.map((n) => ({
          id: getNodeId(n),
          labels: n._labels || [],
          properties: n,
        }));
        legacyNodes.forEach(addNode);

        // Relationship start/end are unavailable in legacy payload, so infer using node order.
        val._relationships.forEach((r, i) => {
          const from = legacyNodes[i]?.id;
          const to = legacyNodes[i + 1]?.id;
          if (from && to) {
            addEdge({
              startNode: from,
              endNode: to,
              type: r._type || r.type || 'RELATED_TO',
            });
          }
        });
        return;
      }

      // If it looks like a Neo4j node (has labels array or elementId)
      if (Array.isArray(val.labels) || val.elementId) {
        addNode(val);
      }

      if (val.type && (val.startNode || val.endNode)) {
        addEdge(val);
      }
    });
  });

  // If rows only contain flat property maps (e.g., {roleName: "Admin", policyArn: "..."}),
  // create simple nodes from each unique non-null string value
  if (nodeMap.size === 0 && rows.length > 0) {
    rows.forEach((row, rIdx) => {
      Object.entries(row).forEach(([key, val]) => {
        if (val && typeof val === 'string') {
          const id = `${key}:${val}`;
          if (!nodeMap.has(id)) {
            nodeMap.set(id, {
              id,
              label: String(val).length > 30 ? String(val).substring(0, 30) + '…' : String(val),
              group: key,
              color: '#3B82F6',
              font: { color: '#e2e8f0', size: 10 },
              _raw: { labels: [key], properties: row },
            });
          }
        }
      });

      // Link columns within the same row
      const keys = Object.keys(row).filter(k => row[k] && typeof row[k] === 'string');
      for (let i = 0; i < keys.length - 1; i++) {
        const fromId = `${keys[i]}:${row[keys[i]]}`;
        const toId = `${keys[i + 1]}:${row[keys[i + 1]]}`;
        const edgeKey = `${fromId}-${toId}`;
        if (!seenEdges.has(edgeKey) && nodeMap.has(fromId) && nodeMap.has(toId)) {
          seenEdges.add(edgeKey);
          edgeSet.push({
            from: fromId, to: toId,
            arrows: 'to',
            color: { color: '#4a5568', hover: '#718096' },
            font: { color: '#718096', size: 9, strokeWidth: 0 },
          });
        }
      }
    });
  }

  return { nodes: [...nodeMap.values()], edges: edgeSet };
}

const VIS_OPTIONS = {
  physics: {
    solver: 'forceAtlas2Based',
    forceAtlas2Based: { gravitationalConstant: -80, springLength: 120 },
    stabilization: { iterations: 100 },
  },
  interaction: { hover: true, tooltipDelay: 200 },
  nodes: { shape: 'dot', size: 16, borderWidth: 2, shadow: true },
  edges: { smooth: { type: 'continuous' } },
  layout: { improvedLayout: true },
};

export default function Graph() {
  const location = useLocation();
  const navigate = useNavigate();
  const containerRef = useRef(null);
  const networkRef = useRef(null);
  const nodesDataSetRef = useRef(null);
  const [selectedNode, setSelectedNode] = useState(null);
  const [schema, setSchema] = useState(null);
  const [loading, setLoading] = useState(true);
  const [stats, setStats] = useState({ nodes: 0, edges: 0 });
  const [queryMode, setQueryMode] = useState(null); // null = full graph, object = query subgraph
  const [showSidebar, setShowSidebar] = useState(true);
  const [rightTab, setRightTab] = useState('queries'); // 'queries' | 'pathfinder'
  const [showLegend, setShowLegend] = useState(true);

  const queryData = location.state?.queryGraphData;

  // Load schema (for legend)
  useEffect(() => {
    fetchGraphSchema().then(setSchema).catch(console.error);
  }, []);

  /**
   * Render graph data into the vis-network canvas.
   * Creates the network on first call; uses setData for subsequent calls.
   */
  const renderGraph = (graphNodes, graphEdges) => {
    const nodes = new DataSet(graphNodes);
    const edges = new DataSet(graphEdges);
    nodesDataSetRef.current = nodes;
    setStats({ nodes: graphNodes.length, edges: graphEdges.length });

    const options = { ...VIS_OPTIONS, physics: { ...VIS_OPTIONS.physics } };
    if (graphNodes.length > 200) {
      options.physics.enabled = false;
    }

    if (containerRef.current && !networkRef.current) {
      // First time — create the Network instance
      networkRef.current = new Network(containerRef.current, { nodes, edges }, options);
      networkRef.current.on('click', (params) => {
        if (params.nodes.length > 0) {
          setSelectedNode(nodes.get(params.nodes[0]));
        } else {
          setSelectedNode(null);
        }
      });
    } else if (networkRef.current) {
      // Subsequent — imperatively update data, don't re-mount
      networkRef.current.setOptions(options);
      networkRef.current.setData({ nodes, edges });
      // Re-bind click handler since DataSet changed
      networkRef.current.off('click');
      networkRef.current.on('click', (params) => {
        if (params.nodes.length > 0) {
          setSelectedNode(nodes.get(params.nodes[0]));
        } else {
          setSelectedNode(null);
        }
      });
      networkRef.current.fit();
    }
    setLoading(false);
  };

  // Main data loading effect
  useEffect(() => {
    let cancelled = false;

    (async () => {
      setLoading(true);
      setSelectedNode(null);

      if (queryData) {
        // === Query subgraph mode ===
        setQueryMode(queryData);
        let graphResult;

        // Prefer graph_data from the API if available
        if (queryData.graph_data && (queryData.graph_data.nodes?.length || queryData.graph_data.edges?.length)) {
          graphResult = buildGraphData(queryData.graph_data);
        } else if (queryData.rows?.length) {
          // Fall back to building graph from tabular rows
          graphResult = buildGraphFromRows(queryData.rows);
        } else {
          graphResult = { nodes: [], edges: [] };
        }

        if (!cancelled) renderGraph(graphResult.nodes, graphResult.edges);
      } else {
        // === Full graph mode ===
        setQueryMode(null);
        try {
          const data = await fetchGraphNodes();
          if (cancelled) return;
          const graphResult = buildGraphData(data);
          renderGraph(graphResult.nodes, graphResult.edges);
        } catch (err) {
          console.error('Graph load failed:', err);
          setLoading(false);
        }
      }
    })();

    return () => { cancelled = true; };
    // Re-run when queryData changes (navigated from Query page or cleared)
  }, [queryData]);

  const handleShowFullGraph = () => {
    // Navigate to the same path but without state, clearing the query subgraph
    navigate('/graph', { replace: true, state: null });
    // Since location.state is still cached, force a full data reload
    setQueryMode(null);
    setLoading(true);
    fetchGraphNodes()
      .then((data) => {
        const graphResult = buildGraphData(data);
        renderGraph(graphResult.nodes, graphResult.edges);
      })
      .catch(console.error);
  };

  const handlePredefinedQuery = async (query) => {
    setLoading(true);
    try {
      const response = await runGraphQuery(query.cypher);
      
      // Update our query data structure to match what buildGraphFromRows expects
      const newQueryData = {
        question: query.name,
        cypher: query.cypher,
        rows: response.rows,
      };
      
      setQueryMode(newQueryData);
      const graphResult = buildGraphFromRows(response.rows);
      renderGraph(graphResult.nodes, graphResult.edges);
    } catch (err) {
      console.error('Failed to run predefined query:', err);
      // Fallback state on error
      setLoading(false);
    }
  };

  const handlePathFound = (pathData) => {
    setQueryMode(pathData);
    const graphResult = buildGraphData(pathData);
    renderGraph(graphResult.nodes, graphResult.edges);
  };

  return (
    <div className="flex gap-3 h-[calc(100vh-8rem)]">
      {/* Graph Canvas — takes all remaining space */}
      <div className="flex-1 min-w-0 bg-[var(--color-bg-card)] border border-[var(--color-border)] rounded-xl overflow-hidden relative">
        {loading && (
          <div className="absolute inset-0 flex items-center justify-center bg-[var(--color-bg-deep)]/80 z-10">
            <div className="text-sm text-slate-400 animate-pulse">Loading graph…</div>
          </div>
        )}
        <div ref={containerRef} className="w-full h-full" />

        {/* Stats overlay — top left */}
        <div className="absolute top-3 left-3 flex items-center gap-2 bg-[var(--color-bg-panel)]/80 backdrop-blur-sm border border-[var(--color-border)] rounded-lg px-3 py-1.5 z-20">
          <span className="text-xs text-slate-400 font-medium">
            {stats.nodes} nodes · {stats.edges} edges
          </span>
          {queryMode && <span className="text-xs text-[var(--color-info)] font-medium">· query result</span>}
        </div>

        {/* Query mode banner — top center */}
        {queryMode && (
          <div className="absolute top-3 left-1/2 -translate-x-1/2 bg-[var(--color-info)]/10 backdrop-blur-sm border border-[var(--color-info)]/30 rounded-lg px-4 py-2 flex items-center gap-3 max-w-lg z-20 animate-fade-in">
            <Terminal size={14} className="text-[var(--color-info)] flex-shrink-0" />
            <div className="flex-1 min-w-0">
              <p className="text-xs text-[var(--color-info)] font-medium">Query Subgraph</p>
              <p className="text-xs text-slate-400 truncate">{queryMode.question}</p>
            </div>
            <button
              onClick={handleShowFullGraph}
              className="p-1 text-slate-400 hover:text-white transition-colors flex-shrink-0 cursor-pointer"
              title="Show full graph"
            >
              <X size={14} />
            </button>
          </div>
        )}

        {/* Legend overlay — bottom right */}
        <div className="absolute bottom-3 right-3 z-20">
          <div className="bg-[var(--color-bg-panel)]/90 backdrop-blur-sm border border-[var(--color-border)] rounded-lg overflow-hidden">
            <button
              onClick={() => setShowLegend(!showLegend)}
              className="flex items-center justify-between w-full px-3 py-2 text-xs font-medium text-slate-400 hover:text-white transition-colors cursor-pointer"
            >
              <span>Legend</span>
              {showLegend ? <ChevronDown size={12} /> : <ChevronUp size={12} />}
            </button>
            {showLegend && (
              <div className="px-3 pb-2.5 grid grid-cols-2 gap-x-4 gap-y-1">
                {Object.entries(NODE_COLORS).map(([label, color]) => (
                  <div key={label} className="flex items-center gap-1.5 text-xs">
                    <span className="w-2.5 h-2.5 rounded-full flex-shrink-0" style={{ backgroundColor: color }} />
                    <span className="text-slate-300">{label}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Controls overlay — bottom left */}
        <div className="absolute bottom-3 left-3 flex gap-1.5 z-20">
          <button onClick={() => networkRef.current?.fit()} className="p-2 bg-[var(--color-bg-panel)]/90 backdrop-blur-sm border border-[var(--color-border)] rounded-lg hover:bg-white/10 text-slate-400 hover:text-white transition-colors cursor-pointer" title="Fit to view">
            <Maximize2 size={15} />
          </button>
          <button onClick={() => networkRef.current?.moveTo({ scale: (networkRef.current?.getScale() || 1) * 1.3 })} className="p-2 bg-[var(--color-bg-panel)]/90 backdrop-blur-sm border border-[var(--color-border)] rounded-lg hover:bg-white/10 text-slate-400 hover:text-white transition-colors cursor-pointer" title="Zoom in">
            <ZoomIn size={15} />
          </button>
          <button onClick={() => networkRef.current?.moveTo({ scale: (networkRef.current?.getScale() || 1) / 1.3 })} className="p-2 bg-[var(--color-bg-panel)]/90 backdrop-blur-sm border border-[var(--color-border)] rounded-lg hover:bg-white/10 text-slate-400 hover:text-white transition-colors cursor-pointer" title="Zoom out">
            <ZoomOut size={15} />
          </button>
          {queryMode && (
            <button
              onClick={handleShowFullGraph}
              className="px-3 py-2 bg-[var(--color-bg-panel)]/90 backdrop-blur-sm border border-[var(--color-border)] rounded-lg hover:bg-white/10 text-slate-400 hover:text-white text-xs font-medium cursor-pointer transition-colors"
            >
              Show Full Graph
            </button>
          )}
        </div>

        {/* Node Detail floating panel — top right */}
        {selectedNode && (
          <div className="absolute top-3 right-3 w-72 max-h-[60%] bg-[var(--color-bg-panel)]/95 backdrop-blur-sm border border-[var(--color-border)] rounded-xl p-4 overflow-y-auto z-30 animate-fade-in shadow-xl">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <span
                  className="w-3 h-3 rounded-full"
                  style={{ backgroundColor: selectedNode.color }}
                />
                <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  {selectedNode.group}
                </span>
              </div>
              <button
                onClick={() => setSelectedNode(null)}
                className="p-1 text-slate-500 hover:text-white transition-colors cursor-pointer"
              >
                <X size={14} />
              </button>
            </div>
            <h3 className="text-base font-semibold text-white mb-3 break-all">{selectedNode.label}</h3>
            <div className="space-y-1.5">
              {selectedNode._raw && Object.entries(selectedNode._raw.properties || {}).map(([key, val]) => (
                <div key={key} className="flex justify-between text-xs border-b border-[var(--color-border)]/50 pb-1">
                  <span className="text-slate-400 mr-2 shrink-0">{key}</span>
                  <span className="text-white font-mono text-[11px] max-w-[160px] truncate text-right" title={String(val)}>
                    {String(val)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Sidebar toggle button — when sidebar is hidden */}
        {!showSidebar && (
          <button
            onClick={() => setShowSidebar(true)}
            className="absolute top-3 right-3 p-2 bg-[var(--color-bg-panel)]/90 backdrop-blur-sm border border-[var(--color-border)] rounded-lg hover:bg-white/10 text-emerald-400 hover:text-emerald-300 transition-colors cursor-pointer z-20 shadow-lg"
            title="Open sidebar"
          >
            <Menu size={16} />
          </button>
        )}
      </div>

      {/* Right Sidebar: Queries / PathFinder Tab Panel */}
      <div
        className={`bg-[var(--color-bg-card)] rounded-xl relative transition-all duration-300 ease-in-out flex flex-col shrink-0 ${
          showSidebar ? 'w-[300px] p-4 border border-[var(--color-border)] opacity-100' : 'w-0 p-0 border-0 overflow-hidden opacity-0'
        }`}
      >
        <div className={`transition-opacity duration-300 h-full overflow-hidden flex flex-col ${showSidebar ? 'opacity-100' : 'opacity-0 pointer-events-none'}`}>
          {/* Tab Toggle */}
          <div className="flex border-b border-[var(--color-border)] mb-3">
            <button
              onClick={() => setRightTab('queries')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 text-xs font-medium transition-colors cursor-pointer ${
                rightTab === 'queries'
                  ? 'text-emerald-400 border-b-2 border-emerald-400'
                  : 'text-slate-500 hover:text-slate-300'
              }`}
            >
              <Database size={12} /> Queries
            </button>
            <button
              onClick={() => setRightTab('pathfinder')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-2 text-xs font-medium transition-colors cursor-pointer ${
                rightTab === 'pathfinder'
                  ? 'text-cyan-400 border-b-2 border-cyan-400'
                  : 'text-slate-500 hover:text-slate-300'
              }`}
            >
              <Route size={12} /> Path Finder
            </button>
            <button
              onClick={() => setShowSidebar(false)}
              className="p-1.5 ml-1 hover:bg-white/10 text-slate-400 hover:text-white rounded-lg transition-colors cursor-pointer"
              title="Close Sidebar"
            >
              <X size={14} />
            </button>
          </div>

          {/* Query Info (shown in query mode under tabs) */}
          {queryMode && rightTab === 'queries' && (
            <div className="mb-3 bg-[var(--color-bg-deep)]/50 border border-[var(--color-border)] rounded-lg p-3">
              <div className="flex items-center gap-1.5 mb-1.5">
                <Info size={12} className="text-[var(--color-info)]" />
                <span className="text-xs font-medium text-[var(--color-info)]">Active Query</span>
              </div>
              <p className="text-xs text-white mb-1.5">{queryMode.question}</p>
              {queryMode.cypher && (
                <pre className="text-[10px] text-emerald-400 font-mono bg-[var(--color-bg-deep)] rounded-md p-2 overflow-x-auto whitespace-pre-wrap max-h-20">
                  {queryMode.cypher}
                </pre>
              )}
            </div>
          )}

          {/* Tab Content */}
          <div className="flex-1 overflow-y-auto min-h-0">
            {rightTab === 'queries' ? (
              <PredefinedQueries
                onRunQuery={handlePredefinedQuery}
                isLoading={loading}
                onClose={() => setShowSidebar(false)}
              />
            ) : (
              <PathFinder
                onPathFound={handlePathFound}
                isLoading={loading}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
