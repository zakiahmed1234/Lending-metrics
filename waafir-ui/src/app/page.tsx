'use client';

import React, { useState, useEffect } from 'react';
import dynamic from 'next/dynamic';
import { Loader2, CheckCircle2, AlertCircle, Database, LayoutDashboard, Table as TableIcon, PieChart as PieChartIcon, Settings, BarChart3, ChevronRight, UserPlus, UploadCloud, Eye, X, Globe, Building2, Trash2 } from 'lucide-react';

const Plot = dynamic(() => import('react-plotly.js'), { ssr: false });

type Status = 'pending' | 'loading' | 'success' | 'error';
type Tab = 'control' | 'analytics';
type Step = 'lender' | 'ingest' | 'dashboard';

export default function WaafirIntegratedEngine() {
  const [step, setStep] = useState<Step>('lender');
  const [activeTab, setActiveTab] = useState<Tab>('control');
  
  // Lender Data
  const [lenderName, setLenderName] = useState('New Lender Corp');
  const [startupId, setStartupId] = useState(typeof crypto !== 'undefined' ? crypto.randomUUID() : '');
  const [country, setCountry] = useState('KE');
  const [lenderId, setLenderId] = useState('');
  const [lenderApiKey, setLenderApiKey] = useState('');
  
  // Ingestion Statuses
  const [statuses, setStatuses] = useState<Record<string, Status>>({
    ingest: 'pending',
    pipeline: 'pending',
    metrics: 'pending',
  });
  
  // Analytics Data
  const [allGraphs, setAllGraphs] = useState<Record<string, any>>({});
  const [selectedGraphKey, setSelectedGraphKey] = useState<string>('status_distribution');
  const [loanState, setLoanState] = useState<any[] | null>(null);
  
  // Preview Data
  const [previewData, setPreviewData] = useState<{headers: string[], data: any[][], type: string} | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const updateStatus = (step: string, status: Status) => {
    setStatuses(prev => ({ ...prev, [step]: status }));
  };

  const createLender = async () => {
    console.log("Attempting to create lender...");
    updateStatus('ingest', 'loading');
    
    try {
      const res = await fetch('/api/pipeline', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          action: 'create-lender',
          payload: {
            lender_name: lenderName,
            startup_id: startupId,
            country: country,
          }
        }),
      });
      const data = await res.json();
      console.log("Create Lender Response:", data);
      if (!res.ok) throw new Error(data.error || 'Lender creation failed');
      
      console.log(`Setting lenderId: ${data.resource_id}`);
      setLenderId(data.resource_id);
      setLenderApiKey(data.data.lender_api_key);
      setStep('ingest');
      updateStatus('ingest', 'pending');
    } catch (e: any) {
      console.error("Create Lender Error:", e);
      alert(e.message);
      updateStatus('ingest', 'error');
    }
  };

  const runIngest = async (presetId: string) => {
    console.log(`Starting ingest for preset ${presetId}. Current lenderId: ${lenderId}`);
    updateStatus('ingest', 'loading');
    const types = ['borrowers', 'loans', 'actual_payments', 'scheduled_repayments', 'collateral', 'collateral_valuation'];
    
    try {
      for (const type of types) {
        console.log(`Ingesting ${type}...`);
        const formData = new FormData();
        formData.append('preset', presetId);
        formData.append('type', type);
        formData.append('lender_id', lenderId);
        formData.append('api_key', lenderApiKey);

        const res = await fetch('/api/ingest', { method: 'POST', body: formData });
        console.log(`Ingest response for ${type}:`, res.status);
        if (!res.ok) {
          const errorData = await res.json();
          throw new Error(`Failed on ${type}: ${errorData.error || 'Unknown API Error'}`);
        }
      }
      console.log("All ingest calls successful.");
      updateStatus('ingest', 'success');
      updateStatus('pipeline', 'loading');

      // Trigger Pipeline
      console.log("Triggering metrics pipeline...");
      const pipelineRes = await fetch('/api/pipeline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'run-metrics', lender_id: lenderId }),
      });
      console.log("Pipeline response status:", pipelineRes.status);
      if (!pipelineRes.ok) throw new Error('Metrics Pipeline Failed');

      console.log("Pipeline successful, setting step to dashboard.");
      updateStatus('pipeline', 'success');
      setStep('dashboard');
      await loadData(lenderId);
    } catch (e: any) {
      console.error("Run Ingest Error:", e);
      alert(e.message);
      updateStatus('ingest', 'error');
    }
  };

  const loadData = async (targetLenderId: string) => {
    updateStatus('metrics', 'loading');
    try {
      const tableRes = await fetch(`/api/debug-parquet?lender_id=${targetLenderId}`);
      const tableData = await tableRes.json();
      if (tableData && !tableData.error) setLoanState(tableData);

      const graphRes = await fetch(`/api/graphs?lender_id=${targetLenderId}`);
      const graphData = await graphRes.json();
      if (graphData && !graphData.error) {
        const parsed: Record<string, any> = {};
        Object.entries(graphData).forEach(([k, v]) => {
          parsed[k] = typeof v === 'string' ? JSON.parse(v) : v;
        });
        setAllGraphs(parsed);
      }
      updateStatus('metrics', 'success');
    } catch (e) {
      updateStatus('metrics', 'error');
    }
  };

  const fetchPreview = async (preset: string, type: string) => {
    setLoadingPreview(true);
    try {
      const res = await fetch(`/api/preset-preview?preset=${preset}&type=${type}`);
      const data = await res.json();
      setPreviewData(data);
    } catch (e) {
      alert('Failed to load preview');
    } finally {
      setLoadingPreview(false);
    }
  };

  const reset = () => {
    setStep('lender');
    setLenderId('');
    setLenderApiKey('');
    setAllGraphs({});
    setLoanState(null);
    setStatuses({ ingest: 'pending', pipeline: 'pending', metrics: 'pending' });
  };

  return (
    <div className="max-w-7xl mx-auto py-12 px-6 font-sans text-slate-900 bg-neutral-50 min-h-screen">
      {/* Dynamic Header */}
      <header className="mb-12 flex justify-between items-start">
        <div>
          <div className="flex items-center gap-3 mb-2">
            <div className="p-2 bg-black text-white rounded-lg">
              <Database size={24} />
            </div>
            <h1 className="text-3xl font-black tracking-tight uppercase">Waafir Integrated Engine</h1>
          </div>
          <div className="flex items-center gap-4 text-slate-400 font-bold text-[10px] uppercase tracking-widest">
            <span className={step === 'lender' ? 'text-black' : ''}>1. Lender Identity</span>
            <ChevronRight size={12} />
            <span className={step === 'ingest' ? 'text-black' : ''}>2. Dataset Ingestion</span>
            <ChevronRight size={12} />
            <span className={step === 'dashboard' ? 'text-black' : ''}>3. Extraction Analytics</span>
          </div>
        </div>
        {step === 'dashboard' && (
          <button onClick={reset} className="flex items-center gap-2 bg-white text-red-600 border border-red-100 px-4 py-2 rounded-lg text-[10px] font-black hover:bg-red-50">
            <Trash2 size={14} /> NEW SESSION
          </button>
        )}
      </header>

      {/* Step 1: Lender Section */}
      {step === 'lender' && (
        <div className="max-w-2xl mx-auto mt-20">
          <div className="bg-white p-10 rounded-3xl border border-slate-200 shadow-xl shadow-slate-200/50 space-y-8">
            <div className="flex items-center gap-4 border-b border-slate-100 pb-6">
              <div className="p-3 bg-zinc-100 rounded-2xl text-black">
                <UserPlus size={32} />
              </div>
              <div>
                <h2 className="text-xl font-black uppercase">Create Business Profile</h2>
                <p className="text-slate-400 text-xs font-medium">Define your lender identity to begin processing</p>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-6">
              <div className="space-y-2">
                <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest ml-1">Lender Name</label>
                <div className="relative">
                   <Building2 className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-300" size={18} />
                   <input value={lenderName} onChange={e=>setLenderName(e.target.value)} className="w-full bg-slate-50 border-2 border-slate-100 rounded-2xl p-4 pl-12 text-sm font-bold outline-none focus:border-black transition-all" />
                </div>
              </div>
              <div className="space-y-2">
                <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest ml-1">Market (Country)</label>
                <div className="relative">
                   <Globe className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-300" size={18} />
                   <select value={country} onChange={e=>setCountry(e.target.value)} className="w-full bg-slate-50 border-2 border-slate-100 rounded-2xl p-4 pl-12 text-sm font-bold outline-none focus:border-black appearance-none transition-all">
                      <option value="KE">Kenya (KES)</option>
                      <option value="UG">Uganda (UGX)</option>
                      <option value="NG">Nigeria (NGN)</option>
                      <option value="GH">Ghana (GHS)</option>
                   </select>
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <label className="text-[10px] font-black text-slate-400 uppercase tracking-widest ml-1">Global Startup ID</label>
              <input value={startupId} onChange={e=>setStartupId(e.target.value)} className="w-full bg-slate-50 border-2 border-slate-100 rounded-2xl p-4 text-sm font-mono outline-none focus:border-black transition-all" />
            </div>

            <button onClick={createLender} disabled={statuses.ingest === 'loading'} className="w-full bg-black text-white py-5 rounded-2xl text-sm font-black flex items-center justify-center gap-3 hover:bg-zinc-800 transition-all shadow-lg shadow-black/20 active:scale-[0.98]">
              {statuses.ingest === 'loading' ? <Loader2 className="animate-spin" /> : <>CONTINUE TO INGESTION <ChevronRight size={18} /></>}
            </button>
          </div>
        </div>
      )}

      {/* Step 2: Ingestion Section */}
      {step === 'ingest' && (
        <div className="space-y-10">
          <div className="text-center max-w-xl mx-auto space-y-4">
            <h2 className="text-2xl font-black uppercase">Select Dataset Configuration</h2>
            <p className="text-slate-400 font-medium text-sm px-10">Choose a preset dataset to load into the engine or simulate a real-world high-volume environment.</p>
          </div>

          <div className="grid grid-cols-3 gap-8">
            {[1, 2, 3].map(id => (
              <div key={id} className="bg-white p-8 rounded-3xl border border-slate-200 shadow-sm flex flex-col items-center text-center space-y-6 group hover:border-black transition-all hover:shadow-xl hover:shadow-slate-200/50">
                <div className="w-16 h-16 bg-slate-50 rounded-2xl flex items-center justify-center text-slate-400 group-hover:bg-black group-hover:text-white transition-all">
                  <UploadCloud size={32} />
                </div>
                <div>
                  <h3 className="font-black text-lg uppercase">Preset Dataset {id}</h3>
                  <p className="text-slate-400 text-xs mt-1">
                    {id === 1 ? 'Standard historical data' : id === 2 ? 'High-volume transaction stress-test' : 'Real-time multi-currency dataset'}
                  </p>
                </div>
                
                <div className="grid grid-cols-2 gap-3 w-full pt-4">
                   <button onClick={() => fetchPreview(id.toString(), 'loans')} className="flex items-center justify-center gap-2 text-[10px] font-black uppercase tracking-tighter border border-slate-200 py-3 rounded-xl hover:bg-slate-50">
                     <Eye size={14} /> Sample
                   </button>
                   <button onClick={() => runIngest(id.toString())} disabled={statuses.ingest === 'loading'} className="flex items-center justify-center gap-2 bg-black text-white text-[10px] font-black uppercase tracking-tighter py-3 rounded-xl hover:bg-zinc-800 disabled:opacity-50">
                     {statuses.ingest === 'loading' ? <Loader2 className="animate-spin" size={14} /> : 'Ingest'}
                   </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Step 3: Analytics Section */}
      {step === 'dashboard' && (
        <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-700">
          <div className="flex justify-between items-center bg-white p-2 rounded-2xl border border-slate-200 shadow-sm w-fit">
            <button onClick={() => setActiveTab('control')} className={`px-8 py-3 rounded-xl text-xs font-black transition-all flex items-center gap-2 ${activeTab === 'control' ? 'bg-black text-white' : 'text-slate-400 hover:text-slate-600'}`}>
              <Settings size={14} /> ENGINE CONTROL
            </button>
            <button onClick={() => setActiveTab('analytics')} className={`px-8 py-3 rounded-xl text-xs font-black transition-all flex items-center gap-2 ${activeTab === 'analytics' ? 'bg-black text-white' : 'text-slate-400 hover:text-slate-600'}`}>
              <BarChart3 size={14} /> ANALYTICS HUB
            </button>
          </div>

          {activeTab === 'control' ? (
            <div className="grid grid-cols-12 gap-8">
              {/* Profile Card */}
              <div className="col-span-4 bg-white p-8 rounded-3xl border border-slate-200 shadow-sm space-y-8 h-fit">
                <div>
                  <h3 className="text-xs font-black uppercase text-slate-400 tracking-widest mb-4">Lender Identity</h3>
                  <div className="space-y-4">
                    <div>
                      <p className="text-[10px] font-black text-slate-300 uppercase">Lender Name</p>
                      <p className="font-black text-lg">{lenderName}</p>
                    </div>
                    <div>
                      <p className="text-[10px] font-black text-slate-300 uppercase">Country / Market</p>
                      <p className="font-black text-slate-600">{country === 'KE' ? 'Kenya' : country === 'UG' ? 'Uganda' : country}</p>
                    </div>
                    <div className="p-3 bg-slate-50 rounded-xl border border-slate-100">
                      <p className="text-[9px] font-black text-slate-400 uppercase">Active API Key</p>
                      <p className="text-[10px] font-mono break-all">{lenderApiKey}</p>
                    </div>
                  </div>
                </div>
                
                <div className="pt-6 border-t border-slate-100">
                  <h3 className="text-xs font-black uppercase text-slate-400 tracking-widest mb-4">System Status</h3>
                  <div className="space-y-3">
                    {['Ingest', 'Pipeline', 'Metrics'].map(s => (
                      <div key={s} className="flex items-center justify-between text-xs font-bold">
                        <span className="text-slate-500">{s}</span>
                        <StatusIcon status={statuses[s.toLowerCase()]} />
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Table Card */}
              <div className="col-span-8 bg-white rounded-3xl border border-slate-200 shadow-sm overflow-hidden flex flex-col h-[600px]">
                <div className="p-6 border-b border-slate-100 flex items-center justify-between bg-zinc-50/50">
                   <div>
                     <h3 className="font-black text-sm uppercase tracking-widest flex items-center gap-2">
                       <TableIcon size={16} /> Recursive Loan State
                     </h3>
                     <p className="text-[9px] font-medium text-slate-400 uppercase mt-1">Direct Extraction from loan_state.parquet</p>
                   </div>
                   {loanState && <span className="bg-black text-white text-[10px] font-black px-3 py-1 rounded-full uppercase tracking-tighter">{loanState.length.toLocaleString()} Rows</span>}
                </div>
                <div className="flex-1 overflow-auto">
                  <table className="w-full text-left text-[11px] border-collapse">
                    <thead className="sticky top-0 bg-white z-10 shadow-sm border-b">
                      <tr className="text-slate-400 uppercase font-black tracking-tighter">
                        <th className="p-4">Loan ID</th>
                        <th className="p-4">MOB</th>
                        <th className="p-4 text-right">Opening</th>
                        <th className="p-4 text-right text-green-600">Cash</th>
                        <th className="p-4 text-right">Closing</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-50">
                      {loanState?.slice(0, 100).map((r, i) => (
                        <tr key={i} className="hover:bg-slate-50/80 transition-colors">
                          <td className="p-4 font-mono text-[9px] text-slate-400">{r.loan_id}</td>
                          <td className="p-4 font-black">{r.period_number}</td>
                          <td className="p-4 text-right font-mono">${Number(r.opening_principal).toFixed(2)}</td>
                          <td className="p-4 text-right font-bold text-green-600 font-mono">${Number(r.cash_received).toFixed(2)}</td>
                          <td className="p-4 text-right font-black font-mono">${Number(r.closing_principal).toFixed(2)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-12 gap-8">
              {/* Metric Nav */}
              <div className="col-span-3 space-y-2 max-h-[70vh] overflow-auto pr-2 custom-scrollbar">
                <h3 className="text-[10px] font-black uppercase text-slate-400 tracking-widest mb-4 ml-2">Analytical Views</h3>
                {Object.keys(allGraphs).length > 0 ? Object.keys(allGraphs).sort().map(k => (
                  <button key={k} onClick={()=>setSelectedGraphKey(k)} className={`w-full text-left px-5 py-4 rounded-2xl text-[11px] font-black transition-all border-2 ${selectedGraphKey === k ? 'bg-black text-white border-black shadow-xl translate-x-1' : 'bg-white text-slate-500 border-transparent hover:border-slate-200'}`}>
                    {k.replace(/_/g, ' ').toUpperCase()}
                  </button>
                )) : <p className="text-xs text-slate-400 italic p-4">Waiting for engine...</p>}
              </div>

              {/* Big Chart */}
              <div className="col-span-9 bg-white p-10 rounded-[2.5rem] border border-slate-200 shadow-sm min-h-[600px] flex flex-col overflow-hidden">
                 <div className="mb-10 flex justify-between items-end">
                    <div>
                      <h2 className="text-3xl font-black tracking-tighter uppercase">{selectedGraphKey.replace(/_/g, ' ')}</h2>
                      <p className="text-slate-400 text-xs font-medium uppercase tracking-widest mt-1">Trino Analytical Pipeline v1.2</p>
                    </div>
                    <StatusIcon status={statuses.metrics} />
                 </div>
                 <div className="flex-1 flex items-center justify-center">
                    {allGraphs[selectedGraphKey] ? (
                       <Plot
                         data={allGraphs[selectedGraphKey].data || []}
                         layout={{
                           ...(allGraphs[selectedGraphKey].layout || {}),
                           autosize: true,
                           margin: { t: 50, b: 100, l: 80, r: 40 },
                           width: undefined,
                           height: undefined,
                           paper_bgcolor: 'rgba(0,0,0,0)',
                           plot_bgcolor: 'rgba(0,0,0,0)',
                           font: { family: 'inherit', size: 10 },
                           legend: { orientation: 'h', y: -0.2, x: 0.5, xanchor: 'center' }
                         }}
                         useResizeHandler={true}
                         style={{ width: '100%', height: '500px' }}
                         config={{ displayModeBar: false, responsive: true }}
                       />
                    ) : <Loader2 className="animate-spin text-slate-200" size={64} />}
                 </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* CSV Preview Modal */}
      {previewData && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-10">
           <div className="bg-white w-full max-w-5xl max-h-[80vh] rounded-[2rem] shadow-2xl overflow-hidden flex flex-col border border-white/20">
              <div className="p-6 border-b border-slate-100 flex items-center justify-between bg-zinc-50">
                 <div>
                   <h3 className="font-black text-lg uppercase tracking-tight flex items-center gap-2">
                     <TableIcon size={20} /> Previewing: {previewData.type}.csv
                   </h3>
                   <p className="text-[10px] font-bold text-slate-400 uppercase tracking-widest">Showing top 20 historical records</p>
                 </div>
                 <button onClick={()=>setPreviewData(null)} className="p-3 hover:bg-slate-200 rounded-full transition-all">
                   <X size={20} />
                 </button>
              </div>
              <div className="flex-1 overflow-auto">
                 <table className="w-full text-left text-xs border-collapse">
                    <thead className="sticky top-0 bg-white shadow-sm border-b">
                       <tr>
                         {previewData.headers.map(h => (
                           <th key={h} className="p-4 font-black text-slate-400 uppercase tracking-tighter">{h}</th>
                         ))}
                       </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-50">
                       {previewData.data.map((row, i) => (
                         <tr key={i} className="hover:bg-slate-50 transition-colors">
                           {row.map((cell: any, j: number) => (
                             <td key={j} className="p-4 text-slate-600 font-medium">{cell}</td>
                           ))}
                         </tr>
                       ))}
                    </tbody>
                 </table>
              </div>
           </div>
        </div>
      )}

      {loadingPreview && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/5">
           <Loader2 className="animate-spin text-black" size={32} />
        </div>
      )}
    </div>
  );
}

function StatusIcon({ status }: { status: Status }) {
  if (status === 'loading') return <Loader2 className="animate-spin text-black" size={16} />;
  if (status === 'success') return <CheckCircle2 className="text-green-500" size={16} fill="currentColor" fillOpacity={0.1} />;
  if (status === 'error') return <AlertCircle className="text-red-500" size={16} />;
  return <div className="w-2.5 h-2.5 rounded-full bg-slate-200" />;
}
