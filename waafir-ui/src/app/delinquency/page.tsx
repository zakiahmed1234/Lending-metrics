'use client';

import React, { useState, useEffect } from 'react';
import { useSearchParams, useRouter } from 'next/navigation';
import { Loader2, Table as TableIcon, ChevronLeft, ChevronRight } from 'lucide-react';
import Navigation from '../components/Navigation';
import { useData } from '../context/DataContext';

type Status = 'loading' | 'success' | 'error';

interface DelinquencyRecord {
  loan_id: string;
  period_number: number;
  period_start: string;
  days_past_due: number;
  dpd_category: string;
  [key: string]: any;
}

export default function DelinquencyTablePage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const lenderId = searchParams.get('lenderId');

  const [status, setStatus] = useState<Status>('loading');
  const [data, setData] = useState<DelinquencyRecord[]>([]);
  const [page, setPage] = useState(0);
  const pageSize = 20;

  const { getDelinquencyData } = useData();

  useEffect(() => {
    if (!lenderId) {
      router.push('/');
      return;
    }

    const fetchData = async () => {
      setStatus('loading');
      try {
        const result = await getDelinquencyData(lenderId);
        setData(result);
        setStatus('success');
      } catch (e) {
        console.error(e);
        setStatus('error');
      }
    };

    fetchData();
  }, [lenderId, router, getDelinquencyData]);

  const paginatedData = data.slice(page * pageSize, (page + 1) * pageSize);
  const totalPages = Math.ceil(data.length / pageSize);

  if (status === 'loading') {
    return (
      <div className="flex flex-col gap-6 items-center justify-center min-h-screen bg-neutral-50 text-black">
        <Loader2 className="animate-spin" size={48} />
        <h1 className="text-xl font-black uppercase tracking-tighter">Loading Delinquency Metrics</h1>
      </div>
    );
  }

  return (
    <div className="max-w-7xl mx-auto py-12 px-6 font-sans">
      <Navigation lenderId={lenderId} activePath="delinquency" />

      <header className="mb-10">
        <h1 className="text-3xl font-black uppercase tracking-tight">Instalment Delinquency</h1>
        <p className="text-slate-400 font-medium tracking-tight">Granular audit of repayment failures and ageing across the portfolio</p>
      </header>

      <div className="bg-white rounded-3xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[10px]">
            <thead>
              <tr className="bg-slate-50 text-slate-500 font-black uppercase tracking-widest border-b border-slate-100">
                <th className="px-6 py-5">Loan ID</th>
                <th className="px-6 py-5">Period (MOB)</th>
                <th className="px-6 py-5">Period Start</th>
                <th className="px-6 py-5 text-center">Category</th>
                <th className="px-6 py-5 text-right">Days Past Due</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50">
              {paginatedData.map((row, i) => (
                <tr key={i} className={`hover:bg-slate-50/50 transition-colors ${row.days_past_due > 0 ? 'bg-red-50/20' : ''}`}>
                  <td className="px-6 py-4 font-mono text-slate-400">{row.loan_id}</td>
                  <td className="px-6 py-4 font-black">Month {row.period_number}</td>
                  <td className="px-6 py-4 font-bold text-slate-500">{new Date(row.period_start).toLocaleDateString()}</td>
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
        
        {/* Pagination */}
        <div className="p-6 border-t border-slate-100 flex items-center justify-between bg-slate-50/30">
          <p className="text-xs font-bold text-slate-400">
            Showing {page * pageSize + 1} - {Math.min((page + 1) * pageSize, data.length)} of {data.length} records
          </p>
          <div className="flex gap-2">
            <button 
              onClick={() => setPage(p => Math.max(0, p - 1))}
              disabled={page === 0}
              className="p-2 border border-slate-200 rounded-xl bg-white hover:bg-slate-50 disabled:opacity-30 transition-all"
            >
              <ChevronLeft size={16} />
            </button>
            <button 
              onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))}
              disabled={page >= totalPages - 1}
              className="p-2 border border-slate-200 rounded-xl bg-white hover:bg-slate-50 disabled:opacity-30 transition-all"
            >
              <ChevronRight size={16} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
