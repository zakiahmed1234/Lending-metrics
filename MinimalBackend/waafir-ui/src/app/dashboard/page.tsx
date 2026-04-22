'use client';

import React, { useState, useEffect } from 'react';
import dynamic from 'next/dynamic';
import { useSearchParams, useRouter } from 'next/navigation';
import { Loader2, AlertCircle, Table as TableIcon, ChevronLeft, ChevronRight } from 'lucide-react';
import Navigation from '../components/Navigation';
import { useData } from '../context/DataContext';

const Plot = dynamic(() => import('react-plotly.js'), { ssr: false });

type Status = 'pending' | 'loading' | 'success' | 'error';

interface DelinquencyRecord {
  loan_id: string;
  period_number: number;
  period_start: string;
  days_past_due: number;
  dpd_category: string;
}

export default function DashboardPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const lenderId = searchParams.get('lenderId');

  const [status, setStatus] = useState<Status>('loading');
  const [allGraphs, setAllGraphs] = useState<Record<string, any>>({});
  const [selectedGraphKey, setSelectedGraphKey] = useState<string>('instalment_delinquency');
  const [delinquencyData, setDelinquencyData] = useState<DelinquencyRecord[]>([]);
  const [page, setPage] = useState(0);
  const pageSize = 20;

  const ALLOWED_GRAPHS = ['instalment_delinquency', 'score_prog', 'unique_borrower_delta', 'grade_dist'];

  const { getGraphData, getDelinquencyData } = useData();

  useEffect(() => {
    if (!lenderId) {
      router.push('/');
      return;
    }

    const loadDashboardData = async () => {
      setStatus('loading');
      try {
        const [graphJson, delinqJson] = await Promise.all([
          getGraphData(lenderId),
          getDelinquencyData(lenderId)
        ]);

        setAllGraphs(graphJson);
        setDelinquencyData(delinqJson);
        setStatus('success');
      } catch (e: any) {
        console.error(e);
        setStatus('error');
      }
    };

    loadDashboardData();
  }, [lenderId, router, getGraphData, getDelinquencyData]);

  const paginatedDelinquency = delinquencyData.slice(page * pageSize, (page + 1) * pageSize);
  const totalPages = Math.ceil(delinquencyData.length / pageSize);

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
          <button onClick={() => router.push('/')} className="mt-6 bg-red-600 text-white px-6 py-2 rounded-lg font-bold">
            Start Over
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto py-12 px-6 font-sans">
      <Navigation lenderId={lenderId} activePath="dashboard" />
      
      <header className="mb-10">
        <h1 className="text-3xl font-black uppercase tracking-tight">Analytics Dashboard</h1>
        <p className="text-slate-400 font-medium">Lender ID: {lenderId}</p>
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
      
      {/* Delinquency Table */}
      <div className="mt-8 bg-white rounded-3xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-6 border-b border-slate-100 flex justify-between items-center bg-slate-50/50">
          <h3 className="font-black uppercase text-xs tracking-widest flex items-center gap-2">
            <TableIcon size={16} /> Instalment Delinquency Audit
          </h3>
          <p className="text-[10px] font-bold text-slate-400 uppercase">Page {page + 1} of {totalPages}</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[10px]">
            <thead>
              <tr className="bg-slate-50 text-slate-500 font-black uppercase tracking-widest border-b border-slate-100">
                <th className="px-6 py-5">Loan ID</th>
                <th className="px-6 py-5">Period</th>
                <th className="px-6 py-5 text-center">Category</th>
                <th className="px-6 py-5 text-right">Days Past Due</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {paginatedDelinquency.map((row, i) => (
                <tr key={i} className="hover:bg-slate-50/50 transition-colors">
                  <td className="px-6 py-4 font-mono text-slate-400">{row.loan_id}</td>
                  <td className="px-6 py-4 font-black">Month {row.period_number}</td>
                  <td className="px-6 py-4 text-center">
                    <span className={`px-3 py-1 rounded-full text-[9px] font-black uppercase ${
                      row.days_past_due > 0 ? 'bg-red-100 text-red-600' : 'bg-green-100 text-green-600'
                    }`}>
                      {row.dpd_category}
                    </span>
                  </td>
                  <td className={`px-6 py-4 text-right font-black ${row.days_past_due > 0 ? 'text-red-600' : 'text-slate-400'}`}>
                    {row.days_past_due} DPD
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="p-4 bg-slate-50/30 border-t border-slate-100 flex justify-end gap-2">
          <button onClick={() => setPage(p => Math.max(0, p - 1))} disabled={page === 0} className="p-2 bg-white border border-slate-200 rounded-xl disabled:opacity-30 transition-all"><ChevronLeft size={16} /></button>
          <button onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))} disabled={page >= totalPages - 1} className="p-2 bg-white border border-slate-200 rounded-xl disabled:opacity-30 transition-all"><ChevronRight size={16} /></button>
        </div>
      </div>
    </div>
  );
}
