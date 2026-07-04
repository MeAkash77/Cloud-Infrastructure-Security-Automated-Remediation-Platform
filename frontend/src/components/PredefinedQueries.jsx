import { Terminal } from 'lucide-react';

const PREDEFINED_QUERIES = [
  {
    name: 'Internet Exposed S3 Buckets',
    description: 'Find S3 buckets accessible directly from the internet',
    cypher: 'MATCH p=(:Internet)-[:CAN_ACCESS_BUCKET]->(b:S3Bucket) RETURN p'
  },
  {
    name: 'Overly Permissive IAM Roles',
    description: 'Find IAM roles with dangerous privilege escalation paths (Star policies)',
    cypher: 'MATCH p=(r:IAMRole)-[:HAS_POLICY]->(pol:IAMPolicy) WHERE pol.document CONTAINS "*" AND pol.document CONTAINS "Allow" RETURN p'
  },
  {
    name: 'Admin Roles',
    description: 'Find roles that have been explicitly flagged as privileged',
    cypher: 'MATCH p=(r:IAMRole {isPrivileged: true}) RETURN p'
  },
  {
    name: 'Users with PrivEsc Vectors',
    description: 'IAM Users with immediate privilege escalation paths to a Role based on Rhino\'s taxonomy',
    cypher: 'MATCH p=(u:IAMUser)-[:CAN_ASSUME|CAN_ESCALATE_TO]->(r:IAMRole) RETURN p'
  },
  {
    name: 'Orphaned Security Groups',
    description: 'Security groups without any EC2 instance members',
    cypher: 'MATCH (sg:SecurityGroup) WHERE NOT (sg)-[:ATTACHED_TO]->(:EC2Instance) RETURN sg'
  }
];

export default function PredefinedQueries({ onRunQuery, isLoading, onClose }) {
  return (
    <div className="flex flex-col h-full">
      <div className="space-y-3 flex-1 overflow-y-auto pr-1">
        {PREDEFINED_QUERIES.map((query, i) => (
          <div 
            key={i}
            className="bg-[var(--color-bg-deep)]/50 border border-[var(--color-border)] rounded-lg p-3 hover:border-emerald-500/50 transition-colors group"
          >
            <div className="flex justify-between items-start mb-1">
              <div className="flex-1 pr-2">
                <h4 className="text-sm font-medium text-emerald-300 group-hover:text-emerald-400 mb-1">{query.name}</h4>
                <p className="text-xs text-slate-400 leading-relaxed">{query.description}</p>
              </div>
              <button
                onClick={() => onRunQuery(query)}
                disabled={isLoading}
                className="p-1.5 bg-emerald-500/10 text-emerald-400 hover:bg-emerald-500/20 rounded-md disabled:opacity-50 disabled:cursor-not-allowed transition-colors cursor-pointer shrink-0 mt-0.5"
                title="Run Query"
              >
                <Terminal size={14} />
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
