'use client';

import React, { useState, useEffect } from 'react';
import dynamic from 'next/dynamic';
import { Loader2, CheckCircle2, AlertCircle, Database, LayoutDashboard, Table as TableIcon, PieChart as PieChartIcon } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';

const Plot = dynamic(() => import('react-plotly.js'), { ssr: false });

type Status = 'pending' | 'loading' | 'success' | 'error';

export default function FullEngineControlPlane() {
  const [statuses, setStatuses] = useState<Record<string, Status>>({
    ingest: 'pending',
    pipeline: 'pending',
    metrics: 'pending',
  });
  const [selectedPreset, setSelectedPreset] = useState('1');
  const [lenderId, setLenderId] = useState('');
  const [lenderApiKey, setLenderApiKey] = useState('');
  const [metrics, setMetrics] = useState<any[] | null>(null);
  const [plotlyData, setPlotlyData] = useState<any | null>(null);
  const [loanState, setLoanState] = useState<any[] | null>(null);

  const updateStatus = (step: string, status: Status) => {
    setStatuses(prev => ({ ...prev, [step]: status }));
  };

  const runFullPipeline = async () => {
    updateStatus('ingest', 'loading');
    updateStatus('pipeline', 'pending');
    updateStatus('metrics', 'pending');
    setMetrics(null);
    setLoanState(null);

    const types = ['borrowers', 'loans', 'actual_payments', 'scheduled_repayments', 'collateral', 'collateral_valuation'];
    let currentLenderId = lenderId;
    let currentApiKey = lenderApiKey;

    try {
      // 1. Ingest
      for (const type of types) {
        const formData = new FormData();
        formData.append('preset', selectedPreset);
        formData.append('type', type);
        if (currentLenderId) formData.append('lender_id', currentLenderId);
        if (currentApiKey) formData.append('api_key', currentApiKey);

        const res = await fetch('/api/ingest', { method: 'POST', body: formData });
        const data = await res.json();
        
        if (!res.ok) throw new Error(`Failed on ${type}: ${data.error || 'Unknown error'}`);
        
        // Capture lender info from first upload (borrowers)
        if (data.lender_id) {
          currentLenderId = data.lender_id;
          setLenderId(data.lender_id);
        }
        if (data.api_key) {
          currentApiKey = data.api_key;
          setLenderApiKey(data.api_key);
        }
      }
      updateStatus('ingest', 'success');

      updateStatus('pipeline', 'loading');
      
      // 2. Run Metrics (DuckDB + Trino)
      const pipelineRes = await fetch('/api/pipeline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'run-metrics', lender_id: currentLenderId }),
      });
      if (!pipelineRes.ok) throw new Error('Metrics Pipeline Failed');

      updateStatus('pipeline', 'success');
      await loadData(currentLenderId);

    } catch (e: any) {
      console.error(e);
      alert(e.message);
      if (statuses.ingest === 'loading') updateStatus('ingest', 'error');
      else updateStatus('pipeline', 'error');
    }
  };

  const loadData = async (targetLenderId?: string) => {
    const idToUse = targetLenderId || lenderId;
    if (!idToUse) return;

    updateStatus('metrics', 'loading');
    const formattedLenderId = `'${idToUse}'`;
    const chartSql = `SELECT DATE_TRUNC('month', CAST(origination_date AS DATE)) as month, SUM(loan_amount) as amount FROM loans WHERE lender_id = ${formattedLenderId} GROUP BY 1 ORDER BY 1 ASC`;

    try {
      // 1. Fetch Chart Data (Trino)
      const chartRes = await fetch(`/api/metrics?query=${encodeURIComponent(chartSql)}`);
      const chartData = await chartRes.json();
      if (chartData.rows) {
        setMetrics(chartData.rows.map((r: any) => ({ 
          month: new Date(r[0]).toLocaleDateString(undefined, { month: 'short' }), 
          amount: r[1] 
        })));
      }

      // 2. Fetch Full Loan State (Python Direct Extraction)
      const tableRes = await fetch(`/api/debug-parquet?lender_id=${idToUse}`);
      const tableData = await tableRes.json();
      
      if (tableData && !tableData.error) {
        setLoanState(tableData);
      }

      // 3. Fetch Plotly Graphs
      try {
        const graphRes = await fetch(`/api/graphs?lender_id=${idToUse}`);
        if (graphRes.ok) {
          const graphData = await graphRes.json();
          if (graphData && !graphData.error && graphData.status_distribution) {
            // Plotly graph is stored as a JSON string within the JSON response
            const parsed = typeof graphData.status_distribution === 'string' 
              ? JSON.parse(graphData.status_distribution) 
              : graphData.status_distribution;
            setPlotlyData(parsed);
          }
        }
      } catch (graphError) {
        console.error('Error fetching Plotly graphs:', graphError);
      }

      updateStatus('metrics', 'success');
    } catch (e) {
      console.error('Error loading data:', e);
      updateStatus('metrics', 'error');
    }
  };

  const clearData = async () => {
    if (!confirm('Are you sure you want to clear all data from MinIO?')) return;
    try {
      const res = await fetch('/api/pipeline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'clear-data' }),
      });
      if (res.ok) {
        alert('Data cleared successfully');
        setLenderId('');
        setLenderApiKey('');
        setMetrics(null);
        setLoanState(null);
        setStatuses({
          ingest: 'pending',
          pipeline: 'pending',
          metrics: 'pending',
        });
      }
      else alert('Failed to clear data');
    } catch (e) {
      console.error(e);
      alert('Error clearing data');
    }
  };

  return (
    <div className="max-w-6xl mx-auto py-12 px-6 font-sans text-slate-900 bg-neutral-50 min-h-screen">
      <header className="mb-12 flex justify-between items-start">
        <div>
          <div className="flex items-center gap-3 mb-2">
            <div className="p-2 bg-black text-white rounded-lg">
              <Database size={24} />
            </div>
            <h1 className="text-3xl font-black tracking-tight">WAAFIR ENGINE</h1>
          </div>
          <p className="text-slate-500 font-medium">Full Recursive Loan State Extraction & Analytics</p>
        </div>
        <button 
          onClick={clearData}
          className="bg-white text-red-600 border border-red-100 px-4 py-2 rounded-lg text-[10px] font-black hover:bg-red-50 transition-all active:scale-[0.98]"
        >
          RESET ENVIRONMENT
        </button>
      </header>

      <div className="grid grid-cols-12 gap-6 mb-12">
        {/* Controls */}
        <div className="col-span-4 bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-6">
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-black uppercase tracking-widest text-slate-400">Configuration</h3>
              <StatusIcon status={statuses.ingest} />
            </div>
            <div className="space-y-2">
              <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">Dataset Preset</label>
              <select 
                value={selectedPreset} 
                onChange={e => setSelectedPreset(e.target.value)}
                className="w-full text-sm border-slate-200 border-2 rounded-xl p-3 outline-none focus:border-black transition-all appearance-none bg-no-repeat bg-right"
                style={{ backgroundImage: 'url("data:image/svg+xml;charset=UTF-8,%3csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'0 0 24 24\' fill=\'none\' stroke=\'currentColor\' stroke-width=\'2\' stroke-linecap=\'round\' stroke-linejoin=\'round\'%3e%3cpolyline points=\'6 9 12 15 18 9\'%3e%3c/polyline%3e%3c/svg%3e")', backgroundSize: '1.5em', backgroundPosition: 'calc(100% - 1em) center' }}
              >
                <option value="1">Standard Preset (Dataset 1)</option>
                <option value="2">High Volume (Dataset 2)</option>
                <option value="3">New Real-time (Dataset 3)</option>
              </select>
            </div>
            
            <div className="space-y-2">
              <label className="text-[10px] font-bold text-slate-400 uppercase tracking-widest ml-1">Lender Identification</label>
              <input 
                type="text"
                value={lenderId}
                onChange={e => setLenderId(e.target.value)}
                placeholder="Auto-generated if empty..."
                className="w-full text-sm border-slate-200 border-2 rounded-xl p-3 outline-none focus:border-black transition-all"
              />
              {lenderApiKey && (
                <div className="mt-2 p-2 bg-slate-50 rounded-lg border border-slate-100">
                  <p className="text-[9px] text-slate-400 font-bold uppercase tracking-tight">Active API Key</p>
                  <p className="text-[10px] font-mono truncate">{lenderApiKey}</p>
                </div>
              )}
            </div>
          </div>

          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-black uppercase tracking-widest text-slate-400">Execution</h3>
              <StatusIcon status={statuses.pipeline} />
            </div>
            <button 
              onClick={runFullPipeline} 
              disabled={statuses.ingest === 'loading' || statuses.pipeline === 'loading'}
              className="w-full bg-black text-white py-4 rounded-xl text-sm font-black hover:bg-zinc-800 disabled:bg-slate-100 disabled:text-slate-400 transition-all flex items-center justify-center gap-2 shadow-lg shadow-black/10 active:scale-[0.98]"
            >
              {statuses.pipeline === 'loading' ? <Loader2 className="animate-spin" size={18} /> : "RUN FULL PIPELINE"}
            </button>
          </div>

          <div className="pt-4 border-t border-slate-100 space-y-2">
            <p className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Pipeline Stack</p>
            <div className="flex flex-wrap gap-2">
              {['MinIO', 'DuckDB', 'Trino', 'Python', 'Parquet'].map(t => (
                <span key={t} className="px-2 py-1 bg-slate-100 text-slate-600 rounded text-[9px] font-bold">{t}</span>
              ))}
            </div>
          </div>
        </div>

        {/* Charts Section */}
        <div className="col-span-8 grid grid-cols-2 gap-4">
          {/* Recharts Chart */}
          <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm flex flex-col">
            <div className="flex items-center justify-between mb-8">
              <h3 className="font-bold flex items-center gap-2">
                <LayoutDashboard size={18} className="text-slate-400" />
                Capital Volume (Trino)
              </h3>
              <StatusIcon status={statuses.metrics} />
            </div>
            <div className="flex-1 min-h-[200px]">
              {metrics ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={metrics}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
                    <XAxis dataKey="month" fontSize={10} tickLine={false} axisLine={false} dy={10} />
                    <YAxis fontSize={10} tickLine={false} axisLine={false} tickFormatter={(v) => `$${v/1000}k`} />
                    <Tooltip 
                      cursor={{fill: '#f8fafc'}} 
                      contentStyle={{ borderRadius: '12px', border: 'none', boxShadow: '0 20px 25px -5px rgba(0,0,0,0.1)' }}
                    />
                    <Bar dataKey="amount" fill="#000" radius={[4, 4, 0, 0]} barSize={32} />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-slate-300 italic text-sm">
                  {statuses.metrics === 'loading' ? 'Loading data...' : 'Waiting for pipeline...'}
                </div>
              )}
            </div>
          </div>

          {/* Plotly Chart */}
          <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm flex flex-col">
            <div className="flex items-center justify-between mb-8">
              <h3 className="font-bold flex items-center gap-2">
                <PieChartIcon size={18} className="text-slate-400" />
                Status Distribution (Plotly)
              </h3>
              <StatusIcon status={statuses.metrics} />
            </div>
            <div className="flex-1 min-h-[200px] flex items-center justify-center overflow-hidden">
              {plotlyData ? (
                <Plot
                  data={plotlyData.data || []}
                  layout={{
                    ...(plotlyData.layout || {}),
                    autosize: true,
                    margin: { t: 30, b: 50, l: 50, r: 20 },
                    width: undefined,
                    height: undefined,
                    paper_bgcolor: 'rgba(0,0,0,0)',
                    plot_bgcolor: 'rgba(0,0,0,0)',
                    legend: { orientation: 'h', y: -0.2, font: { size: 9 } }
                  }}
                  useResizeHandler={true}
                  style={{ width: '100%', height: '100%' }}
                  config={{ displayModeBar: false, responsive: true }}
                />
              ) : (
                <div className="h-full flex items-center justify-center text-slate-300 italic text-sm text-center px-4">
                  {statuses.metrics === 'loading' ? 'Extracting Graphs...' : 'Waiting for metrics pipeline...'}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Full Engine Table */}
      <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-6 border-b border-slate-100 flex items-center justify-between bg-zinc-50/50">
          <div>
            <h3 className="font-black text-lg flex items-center gap-2">
              <TableIcon size={20} className="text-black" />
              Full Recursive State Engine Output
            </h3>
            <p className="text-[10px] text-slate-400 font-bold uppercase tracking-widest mt-1">Direct Extraction from loan_state.parquet (No Limits)</p>
          </div>
          {loanState && (
            <div className="px-4 py-1.5 bg-zinc-900 text-zinc-100 text-[10px] font-black rounded-full tracking-tighter">
              {loanState.length.toLocaleString()} ROWS EXTRACTED
            </div>
          )}
        </div>
        
        <div className="overflow-auto max-h-[600px] relative">
          <table className="w-full text-left border-collapse text-[11px]">
            <thead className="bg-white sticky top-0 z-20 shadow-sm">
              <tr>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter w-1/6">Loan ID</th>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter">MOB</th>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter">Period</th>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter text-right">Opening Bal</th>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter text-right">Interest</th>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter text-right text-green-600">Cash Rec'd</th>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter text-right text-red-600">Write-off</th>
                <th className="p-4 border-b font-black text-slate-400 uppercase tracking-tighter text-right">Closing Bal</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loanState?.map((row, i) => (
                <tr key={i} className="hover:bg-blue-50/30 transition-colors group">
                  <td className="p-4 font-mono text-[9px] text-slate-400 group-hover:text-black">{row.loan_id}</td>
                  <td className="p-4 font-black">{row.period_number}</td>
                  <td className="p-4 text-slate-500">{row.period_start}</td>
                  <td className="p-4 font-mono text-right text-slate-600">${Number(row.opening_principal).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                  <td className="p-4 font-mono text-right text-slate-400">${Number(row.interest_accrued).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                  <td className="p-4 font-mono text-right text-green-600 font-bold">${Number(row.cash_received).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                  <td className="p-4 font-mono text-right text-red-500">${Number(row.write_off_occurred).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                  <td className="p-4 font-mono text-right font-black text-black bg-zinc-50/50 group-hover:bg-blue-100/50">${Number(row.closing_principal).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                </tr>
              ))}
              {!loanState && !statuses.pipeline.includes('loading') && (
                <tr>
                  <td colSpan={8} className="p-32 text-center">
                    <div className="flex flex-col items-center gap-4 opacity-20">
                      <Database size={64} />
                      <p className="font-black uppercase tracking-widest">Run Engine to Extract Data</p>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function StatusIcon({ status }: { status: Status }) {
  if (status === 'loading') return <Loader2 className="animate-spin text-black" size={18} />;
  if (status === 'success') return <CheckCircle2 className="text-green-500" size={18} fill="currentColor" fillOpacity={0.1} />;
  if (status === 'error') return <AlertCircle className="text-red-500" size={18} />;
  return <div className="w-3 h-3 rounded-full bg-slate-200" />;
}
