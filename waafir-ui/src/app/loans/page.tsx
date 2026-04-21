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

  const selectedLoanHistory = useMemo(() => {
    if (!selectedLoanId) return [];
    return loanData
      .filter(d => d.loan_id === selectedLoanId)
      .sort((a, b) => a.period_number - b.period_number);
  }, [selectedLoanId, loanData]);

  const chartData = useMemo(() => {
    if (selectedLoanHistory.length === 0) return [];

    const traces: any[] = [];

    // LEGEND DUMMY TRACES
    traces.push({
      x: [null], y: [null],
      type: 'scatter', mode: 'lines+markers',
      name: 'Balance Down',
      line: { color: '#10b981', width: 4 },
      marker: { color: '#10b981', size: 8 },
      showlegend: true
    });

    traces.push({
      x: [null], y: [null],
      type: 'scatter', mode: 'lines+markers',
      name: 'Flat / Increase',
      line: { color: '#ef4444', width: 4 },
      marker: { color: '#ef4444', size: 8 },
      showlegend: true
    });

    // GEOMETRIC LINE LOGIC
    for (let i = 1; i < selectedLoanHistory.length; i++) {
      const current = selectedLoanHistory[i];
      const prev = selectedLoanHistory[i - 1];

      // HARDCODED GEOMETRY: 
      // If current value is lower than previous, it's green.
      // If current value is same or higher, it's red.
      const isDownward = current.closing_principal < prev.closing_principal;
      const color = isDownward ? '#10b981' : '#ef4444';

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
    }

    return traces;
  }, [selectedLoanHistory]);

  if (status === 'loading') return <div className="flex items-center justify-center min-h-screen font-black uppercase">Loading...</div>;

  return (
    <div className="max-w-7xl mx-auto py-12 px-6 font-sans bg-neutral-50 min-h-screen text-black">
      <header className="mb-10 flex justify-between items-center">
        <div>
          <button onClick={() => router.push(`/dashboard?lenderId=${lenderId}`)} className="text-[10px] font-black text-slate-400 uppercase mb-2 block">
            ← Back
          </button>
          <h1 className="text-4xl font-black uppercase tracking-tighter">Amortization Geometry</h1>
        </div>
      </header>

      <div className="grid grid-cols-12 gap-8">
        {/* Sidebar */}
        <div className="col-span-3">
          <div className="bg-white p-6 rounded-3xl border border-slate-200 shadow-sm mb-4">
             <input 
                type="text" 
                placeholder="Search..."
                className="w-full bg-slate-50 border-none rounded-xl py-2 px-4 text-[11px] font-bold mb-4"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
              />
            <div className="space-y-2 max-h-[60vh] overflow-auto custom-scrollbar">
              {filteredLoanIds.map(id => (
                <button
                  key={id}
                  onClick={() => setSelectedLoanId(id)}
                  className={`w-full text-left px-4 py-3 rounded-xl text-[11px] font-bold border-2 truncate ${
                    selectedLoanId === id ? 'bg-black text-white border-black' : 'bg-slate-50 text-slate-500 border-transparent'
                  }`}
                >
                  {id}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Chart Area */}
        <div className="col-span-9 space-y-6">
          <div className="bg-white p-8 rounded-[2rem] border border-slate-200 shadow-sm h-[60vh]">
            {selectedLoanId ? (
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
                  xaxis: { title: 'MOB', gridcolor: '#f1f5f9', zeroline: false },
                  yaxis: { title: 'BALANCE', gridcolor: '#f1f5f9', zeroline: false }
                }}
                useResizeHandler={true}
                style={{ width: '100%', height: '100%' }}
                config={{ displayModeBar: false, responsive: true }}
              />
            ) : (
              <div className="flex items-center justify-center h-full text-slate-300 font-black uppercase text-xs tracking-widest">Select a Loan</div>
            )}
          </div>

          {selectedLoanId && (
            <div className="bg-white rounded-[2rem] border border-slate-200 overflow-hidden shadow-sm">
              <table className="w-full text-left text-[11px]">
                <thead className="bg-slate-50 text-slate-400 font-black uppercase tracking-widest border-b border-slate-100">
                  <tr>
                    <th className="px-8 py-4">Period</th>
                    <th className="px-8 py-4 text-right">Closing Principal</th>
                    <th className="px-8 py-4 text-center">Trend</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {selectedLoanHistory.map((row, i) => {
                    const prev = i > 0 ? selectedLoanHistory[i-1] : row;
                    const isDown = row.closing_principal < prev.closing_principal;
                    return (
                      <tr key={i}>
                        <td className="px-8 py-4 font-black">Month {row.period_number}</td>
                        <td className={`px-8 py-4 text-right font-mono font-black ${isDown ? 'text-emerald-600' : 'text-red-500'}`}>
                          {currencyFormatter.format(row.closing_principal)}
                        </td>
                        <td className="px-8 py-4 text-center">
                          <span className={`px-3 py-1 rounded-full text-[8px] font-black uppercase ${isDown ? 'bg-emerald-50 text-emerald-600' : 'bg-red-50 text-red-600'}`}>
                            {isDown ? 'Downward' : 'Flat/Up'}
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
    </div>
  );
}
