'use client';

import React, { useState, useEffect, useMemo } from 'react';
import dynamic from 'next/dynamic';
import { useSearchParams, useRouter } from 'next/navigation';
import { Loader2, AlertCircle, Home, ArrowLeft, TrendingDown, Calendar, CreditCard, Search } from 'lucide-react';

const Plot = dynamic(() => import('react-plotly.js'), { ssr: false });

type Status = 'loading' | 'success' | 'error';

interface LoanRecord {
  loan_id: string;
  period_number: number;
  opening_principal: number;
  closing_principal: number;
  interest_accrued: number;
  total_payment_made: number;
  [key: string]: any;
}

const currencyFormatter = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 2,
});

export default function LoanAnalysisPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const lenderId = searchParams.get('lenderId');
  const loanIdFromParams = searchParams.get('loanId');

  const [status, setStatus] = useState<Status>('loading');
  const [loanData, setLoanData] = useState<LoanRecord[]>([]);
  const [selectedLoanId, setSelectedLoanId] = useState<string | null>(loanIdFromParams);
  const [searchTerm, setSearchTerm] = useState('');

  useEffect(() => {
    if (loanIdFromParams && !selectedLoanId) {
      setSelectedLoanId(loanIdFromParams);
    }
  }, [loanIdFromParams, selectedLoanId]);

  useEffect(() => {
    if (!lenderId) {
      router.push('/');
      return;
    }

    const fetchLoanState = async () => {
      setStatus('loading');
      try {
        const res = await fetch(`/api/debug-parquet?lender_id=${lenderId}`);
        const data = await res.json();
        if (data && !data.error) {
          setLoanData(data);
          setStatus('success');
        } else {
          throw new Error(data.error || 'Failed to fetch');
        }
      } catch (e) {
        console.error(e);
        setStatus('error');
      }
    };
    fetchLoanState();
  }, [lenderId, router]);

  const filteredLoanIds = useMemo(() => {
    const ids = Array.from(new Set(loanData.map(d => d.loan_id))).sort();
    if (!searchTerm) return ids;
    return ids.filter(id => id.toLowerCase().includes(searchTerm.toLowerCase()));
  }, [loanData, searchTerm]);

  // DATA PROCESSING: Remove Month 1 and Truncate at 5-month flat streak
  const selectedLoanHistory = useMemo(() => {
    if (!selectedLoanId) return [];
    
    // 1. Filter out Month 1 and sort
    const fullHistory = loanData
      .filter(d => d.loan_id === selectedLoanId && d.period_number > 1)
      .sort((a, b) => a.period_number - b.period_number);

    const truncated = [];
    let consecutiveFlat = 0;

    for (let i = 0; i < fullHistory.length; i++) {
      const current = fullHistory[i];
      const prev = i > 0 ? fullHistory[i - 1] : null;

      // If no prev (first visible month), we compare to its own Opening Principal
      const isDown = prev 
        ? current.closing_principal < prev.closing_principal 
        : current.closing_principal < current.opening_principal;

      if (!isDown) {
        consecutiveFlat++;
      } else {
        consecutiveFlat = 0;
      }

      truncated.push(current);

      // Break if we hit 5 months of no progress
      if (consecutiveFlat >= 5) break;
    }

    return truncated;
  }, [selectedLoanId, loanData]);

  const chartData = useMemo(() => {
    if (selectedLoanHistory.length === 0) return [];

    const traces: any[] = [];

    // LEGEND DUMMY TRACES
    traces.push({
      x: [null], y: [null],
      type: 'scatter', mode: 'lines+markers',
      name: 'Reducing Balance',
      line: { color: '#10b981', width: 4 },
      marker: { color: '#10b981', size: 8 },
      showlegend: true
    });

    traces.push({
      x: [null], y: [null],
      type: 'scatter', mode: 'lines+markers',
      name: 'Flat / Stagnant',
      line: { color: '#ef4444', width: 4 },
      marker: { color: '#ef4444', size: 8 },
      showlegend: true
    });

    // GEOMETRIC SEGMENTS
    for (let i = 0; i < selectedLoanHistory.length; i++) {
      const current = selectedLoanHistory[i];
      const prev = i > 0 ? selectedLoanHistory[i - 1] : null;

      if (prev) {
        const isDown = current.closing_principal < prev.closing_principal;
        const color = isDown ? '#10b981' : '#ef4444';

        traces.push({
          x: [prev.period_number, current.period_number],
          y: [prev.closing_principal, current.closing_principal],
          type: 'scatter',
          mode: 'lines+markers',
          hoverinfo: 'y',
          showlegend: false,
          line: { color: color, width: 4 },
          marker: { color: color, size: 6 },
        });
      } else {
        // Handle the first point in the shifted array
        const isDown = current.closing_principal < current.opening_principal;
        const color = isDown ? '#10b981' : '#ef4444';

        traces.push({
          x: [current.period_number],
          y: [current.closing_principal],
          type: 'scatter',
          mode: 'markers',
          hoverinfo: 'y',
          showlegend: false,
          marker: { color: color, size: 8 },
        });
      }
    }

    return traces;
  }, [selectedLoanHistory]);

  if (status === 'loading') return <div className="flex items-center justify-center min-h-screen font-black uppercase text-slate-400">Processing Loan Trajectory...</div>;

  return (
    <div className="max-w-7xl mx-auto py-12 px-6 font-sans bg-[#fcfcfc] min-h-screen text-black">
      <header className="mb-10 flex justify-between items-end">
        <div>
          <button onClick={() => router.push(`/dashboard?lenderId=${lenderId}`)} className="text-[10px] font-black text-slate-400 uppercase mb-2 block hover:text-black">
            ← Dashboard
          </button>
          <h1 className="text-4xl font-black uppercase tracking-tighter leading-none">Slant Analysis</h1>
          <p className="text-slate-400 text-[10px] font-bold uppercase tracking-widest mt-2">Excluding Initialization Period (Month 1)</p>
        </div>
      </header>

      <div className="grid grid-cols-12 gap-8">
        {/* Sidebar */}
        <div className="col-span-3">
          <div className="bg-white p-6 rounded-[2rem] border border-slate-200 shadow-sm">
             <div className="relative mb-4">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-300" size={14} />
                <input 
                    type="text" 
                    placeholder="Search Loan ID..."
                    className="w-full bg-slate-50 border-none rounded-xl py-2 pl-9 text-[11px] font-bold"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                />
             </div>
            <div className="space-y-2 max-h-[60vh] overflow-auto custom-scrollbar pr-2">
              {filteredLoanIds.map(id => (
                <button
                  key={id}
                  onClick={() => setSelectedLoanId(id)}
                  className={`w-full text-left px-4 py-3 rounded-xl text-[11px] font-bold border-2 truncate transition-all ${
                    selectedLoanId === id ? 'bg-black text-white border-black shadow-lg' : 'bg-slate-50 text-slate-500 border-transparent hover:border-slate-200'
                  }`}
                >
                  {id}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Main Content */}
        <div className="col-span-9 space-y-6">
          <div className="bg-white p-8 rounded-[2rem] border border-slate-200 shadow-sm h-[60vh] flex flex-col relative overflow-hidden">
            {selectedLoanId ? (
              <div className="flex-1">
                <Plot
                    data={chartData}
                    layout={{
                        autosize: true,
                        margin: { t: 20, b: 60, l: 60, r: 20 },
                        paper_bgcolor: 'rgba(0,0,0,0)',
                        plot_bgcolor: 'rgba(0,0,0,0)',
                        font: { family: 'Inter, sans-serif', size: 10 },
                        showlegend: true,
                        legend: { orientation: 'h', y: -0.2, x: 0.5, xanchor: 'center' },
                        xaxis: { title: 'MONTHS ON BOOK', gridcolor: '#f8fafc', zeroline: false },
                        yaxis: { title: 'BALANCE', gridcolor: '#f8fafc', zeroline: false }
                    }}
                    useResizeHandler={true}
                    style={{ width: '100%', height: '100%' }}
                    config={{ displayModeBar: false, responsive: true }}
                />
              </div>
            ) : (
              <div className="flex-1 flex flex-col items-center justify-center text-slate-200 gap-4">
                <TrendingDown size={64} />
                <p className="font-black uppercase tracking-widest text-[10px]">Select a record from the registry</p>
              </div>
            )}
          </div>

          {selectedLoanId && (
            <div className="bg-white rounded-[2rem] border border-slate-200 overflow-hidden shadow-sm">
              <table className="w-full text-left text-[11px]">
                <thead className="bg-slate-50 text-slate-400 font-black uppercase tracking-widest border-b border-slate-100">
                  <tr>
                    <th className="px-8 py-4">Period</th>
                    <th className="px-8 py-4 text-right">Balance</th>
                    <th className="px-8 py-4 text-center">Trend Geometry</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {selectedLoanHistory.map((row, i) => {
                    const prev = i > 0 ? selectedLoanHistory[i-1] : null;
                    const isDown = prev 
                        ? row.closing_principal < prev.closing_principal 
                        : row.closing_principal < row.opening_principal;
                    
                    return (
                      <tr key={i} className="group hover:bg-slate-50/50 transition-colors">
                        <td className="px-8 py-4 font-black">Month {row.period_number}</td>
                        <td className={`px-8 py-4 text-right font-mono font-black ${isDown ? 'text-emerald-600' : 'text-red-500'}`}>
                          {currencyFormatter.format(row.closing_principal)}
                        </td>
                        <td className="px-8 py-4 text-center">
                          <span className={`px-3 py-1 rounded-full text-[8px] font-black uppercase ${isDown ? 'bg-emerald-50 text-emerald-600' : 'bg-red-50 text-red-600'}`}>
                            {isDown ? 'Downward Slant' : 'Flat/Unpaid'}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <style jsx global>{`
        .custom-scrollbar::-webkit-scrollbar { width: 4px; }
        .custom-scrollbar::-webkit-scrollbar-track { background: transparent; }
        .custom-scrollbar::-webkit-scrollbar-thumb { background: #e2e8f0; border-radius: 10px; }
      `}</style>
    </div>
  );
}
