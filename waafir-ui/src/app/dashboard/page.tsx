'use client';

import React, { useState, useEffect } from 'react';
import dynamic from 'next/dynamic';
import { useSearchParams, useRouter } from 'next/navigation';
import { Loader2, CheckCircle2, AlertCircle, Table as TableIcon, BarChart3, Home } from 'lucide-react';

const Plot = dynamic(() => import('react-plotly.js'), { ssr: false });

type Status = 'pending' | 'loading' | 'success' | 'error';

export default function DashboardPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const lenderId = searchParams.get('lenderId');

  const [status, setStatus] = useState<Status>('loading');
  const [allGraphs, setAllGraphs] = useState<Record<string, any>>({});
  const [selectedGraphKey, setSelectedGraphKey] = useState<string>('instalment_delinquency');
  const [loanState, setLoanState] = useState<any[] | null>(null);

  const ALLOWED_GRAPHS = ['instalment_delinquency', 'score_prog', 'unique_borrower_delta', 'grade_dist'];

  useEffect(() => {
    if (!lenderId) {
      // Redirect if no lenderId is provided
      router.push('/');
      return;
    }

    const loadDashboardData = async () => {
      setStatus('loading');
      try {
        // Attempt to load graphs, try up to N times
        let graphData = null;
        for (let i = 0; i < 15; i++) { // Poll for ~75 seconds
          const graphRes = await fetch(`/api/graphs?lender_id=${lenderId}`);
          if (graphRes.ok) {
            graphData = await graphRes.json();
            if (graphData && !graphData.error) {
              break; // Success
            }
          }
          await new Promise(resolve => setTimeout(resolve, 5000)); // Wait 5s before retrying
        }

        if (!graphData || graphData.error) {
          throw new Error('Failed to fetch graph data after multiple attempts.');
        }

        const parsed: Record<string, any> = {};
        Object.entries(graphData).forEach(([k, v]) => {
          parsed[k] = typeof v === 'string' ? JSON.parse(v) : v;
        });
        setAllGraphs(parsed);

        // Load loan state table
        const tableRes = await fetch(`/api/debug-parquet?lender_id=${lenderId}`);
        const tableData = await tableRes.json();
        if (tableData && !tableData.error) {
          setLoanState(tableData);
        } else {
          throw new Error('Failed to fetch loan state table.');
        }

        setStatus('success');
      } catch (e: any) {
        console.error(e);
        setStatus('error');
      }
    };

    loadDashboardData();
  }, [lenderId, router]);

  if (status === 'loading') {
    return (
      <div className="flex flex-col gap-6 items-center justify-center min-h-screen bg-neutral-50 text-black">
        <Loader2 className="animate-spin" size={48} />
        <div className="text-center">
          <h1 className="text-xl font-black uppercase">Analytics Engine is Processing</h1>
          <p className="text-slate-500 font-medium">This may take up to a minute as the pipeline runs...</p>
        </div>
      </div>
    );
  }
  
  if (status === 'error') {
     return (
      <div className="flex flex-col gap-6 items-center justify-center min-h-screen bg-red-50 text-red-900">
        <AlertCircle size={48} />
        <div className="text-center">
          <h1 className="text-xl font-black uppercase">Pipeline Failed</h1>
          <p className="font-medium">Could not retrieve analytics data. Please try again.</p>
          <button onClick={() => router.push('/')} className="mt-6 bg-red-600 text-white px-6 py-2 rounded-lg font-bold">
            Start Over
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto py-12 px-6 font-sans">
       <header className="mb-10 flex justify-between items-center">
        <div>
          <h1 className="text-3xl font-black uppercase tracking-tight">Analytics Dashboard</h1>
          <p className="text-slate-400 font-medium">
            Displaying results for Lender ID: <code className="font-bold text-slate-500">{lenderId}</code>
          </p>
        </div>
        <div className="flex gap-4">
          <button 
            onClick={() => router.push(`/loans?lenderId=${lenderId}`)} 
            className="flex items-center gap-2 text-sm font-bold bg-white border border-slate-200 px-4 py-2 rounded-xl hover:bg-slate-50 transition-all shadow-sm"
          >
            <BarChart3 size={16} /> Loan Explorer
          </button>
          <button onClick={() => router.push('/')} className="flex items-center gap-2 text-sm font-bold text-slate-500 hover:text-black">
            <Home size={16} /> New Session
          </button>
        </div>
      </header>

      <div className="grid grid-cols-12 gap-8">
          <div className="col-span-3 space-y-2 max-h-[80vh] overflow-auto pr-2">
            <h3 className="text-[10px] font-black uppercase text-slate-400 tracking-widest mb-4 ml-2">Analytical Views</h3>
            {Object.keys(allGraphs)
              .filter(k => ALLOWED_GRAPHS.includes(k))
              .sort()
              .map(k => (
                <button key={k} onClick={()=>setSelectedGraphKey(k)} className={`w-full text-left px-5 py-4 rounded-2xl text-xs font-black transition-all border-2 ${selectedGraphKey === k ? 'bg-black text-white border-black shadow-xl' : 'bg-white text-slate-500 border-transparent hover:border-slate-200'}`}>
                  {k.replace(/_/g, ' ').toUpperCase()}
                </button>
              ))}
          </div>

          <div className="col-span-9 bg-white p-8 rounded-3xl border border-slate-200 shadow-sm min-h-[60vh] flex flex-col">
             <h2 className="text-2xl font-black tracking-tighter uppercase mb-8">{selectedGraphKey.replace(/_/g, ' ')}</h2>
             <div className="flex-1 flex items-center justify-center">
                {allGraphs[selectedGraphKey] ? (
                   <Plot
                     data={allGraphs[selectedGraphKey].data || []}
                     layout={{
                       ...(allGraphs[selectedGraphKey].layout || {}),
                       autosize: true,
                       margin: { t: 50, b: 80, l: 80, r: 40 },
                       paper_bgcolor: 'rgba(0,0,0,0)',
                       plot_bgcolor: 'rgba(0,0,0,0)',
                       font: { family: 'inherit', size: 10 },
                       legend: { orientation: 'h', y: -0.2, x: 0.5, xanchor: 'center' }
                     }}
                     useResizeHandler={true}
                     style={{ width: '100%', height: '100%' }}
                     config={{ displayModeBar: false, responsive: true }}
                   />
                ) : <Loader2 className="animate-spin text-slate-200" size={48} />}
             </div>
          </div>
      </div>
      
      {/* Loan State Table */}
      <div className="mt-8 bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-6 border-b">
          <h3 className="font-black text-lg flex items-center gap-2">
            <TableIcon size={20} />
            Full Recursive State Engine Output
          </h3>
        </div>
        <div className="overflow-auto max-h-[600px]">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-white z-10 shadow-sm">
              <tr className="text-slate-500 uppercase font-bold tracking-wider">
                <th className="p-4">Loan ID</th>
                <th className="p-4 text-right">MOB</th>
                <th className="p-4 text-right">Opening Bal</th>
                <th className="p-4 text-right">Closing Bal</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loanState?.map((row, i) => (
                <tr key={i} className="hover:bg-slate-50 group transition-colors">
                  <td className="p-4">
                    <button 
                      onClick={() => router.push(`/loans?lenderId=${lenderId}&loanId=${row.loan_id}`)}
                      className="font-mono text-slate-400 text-[10px] group-hover:text-black group-hover:font-bold transition-all text-left"
                    >
                      {row.loan_id}
                    </button>
                  </td>
                  <td className="p-4 text-right font-bold">{row.period_number}</td>
                  <td className="p-4 text-right font-mono">${Number(row.opening_principal).toFixed(2)}</td>
                  <td className="p-4 text-right font-mono font-bold">${Number(row.closing_principal).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
