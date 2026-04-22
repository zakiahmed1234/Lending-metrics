'use client';

import React, { useState } from 'react';
import { useSearchParams, useRouter } from 'next/navigation';
import { Loader2, UploadCloud, Eye, Terminal } from 'lucide-react';

export default function IngestPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const lenderId = searchParams.get('lenderId');
  const apiKey = searchParams.get('apiKey');

  const [selectedPreset, setSelectedPreset] = useState('1');
  const [isLoading, setIsLoading] = useState(false);
  const [logs, setLogs] = useState<string[]>([]);

  const addLog = (message: string) => {
    setLogs(prev => [...prev, `${new Date().toLocaleTimeString()}: ${message}`]);
  };

  const handleUpload = async () => {
    setIsLoading(true);
    setLogs([]);
    addLog(`Starting ingestion for Lender: ${lenderId}`);

    const types = ['borrowers', 'loans', 'actual_payments', 'scheduled_repayments', 'collateral', 'collateral_valuation'];
    
    try {
      addLog(`Uploading 6 files from Preset ${selectedPreset}...`);
      for (const type of types) {
        const formData = new FormData();
        formData.append('preset', selectedPreset);
        formData.append('type', type);
        formData.append('lender_id', lenderId!);
        formData.append('api_key', apiKey!);

        const res = await fetch('/api/ingest', { method: 'POST', body: formData });
        if (!res.ok) {
          throw new Error(`Upload failed for ${type}.`);
        }
        addLog(`✅ Successfully uploaded ${type}.csv`);
      }
      addLog('All files uploaded. Triggering analytics pipeline...');

      // Trigger Pipeline
      const pipelineRes = await fetch('/api/pipeline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'run-metrics', lender_id: lenderId }),
      });
      if (!pipelineRes.ok) {
        throw new Error('Analytics pipeline failed to start.');
      }
      addLog('🚀 Pipeline triggered! Redirecting to dashboard...');
      
      setTimeout(() => {
        router.push(`/dashboard?lenderId=${lenderId}`);
      }, 2000);

    } catch (e: any) {
      addLog(`❌ ERROR: ${e.message}`);
      setIsLoading(false);
    }
  };
  
  const handleViewData = () => {
    router.push(`/ingest/view?preset=${selectedPreset}`);
  };

  return (
    <div className="flex items-center justify-center min-h-screen bg-neutral-50 font-sans">
      <div className="w-full max-w-4xl">
        <div className="bg-white p-10 rounded-3xl border border-slate-200 shadow-xl shadow-slate-200/50 space-y-8">
          <div className="text-center">
            <h1 className="text-2xl font-black uppercase">Dataset Ingestion</h1>
            <p className="text-sm text-slate-500 mt-1">
              Your Lender ID is <code className="font-bold text-black bg-slate-100 px-2 py-1 rounded-md">{lenderId}</code>
            </p>
          </div>

          <div className="flex items-end gap-4 p-8 bg-slate-50 rounded-2xl border-2 border-slate-100">
            <div className="flex-1 space-y-2">
              <label htmlFor="preset-select" className="text-[10px] font-black text-slate-400 uppercase tracking-widest ml-1">
                Select a Preset Dataset
              </label>
              <select
                id="preset-select"
                value={selectedPreset}
                onChange={(e) => setSelectedPreset(e.target.value)}
                className="w-full bg-white border-2 border-slate-200 rounded-2xl p-4 text-sm font-bold outline-none focus:border-black transition-all appearance-none"
              >
                <option value="1">Preset 1: Standard Historical Data</option>
                <option value="2">Preset 2: High-Volume Stress Test</option>
                <option value="3">Preset 3: Real-time Multi-Currency</option>
              </select>
            </div>
            <button onClick={handleViewData} className="flex-shrink-0 h-14 px-6 bg-white border-2 border-slate-200 rounded-2xl text-xs font-black uppercase tracking-widest flex items-center gap-2 hover:border-black transition-all">
              <Eye size={16} /> View Data
            </button>
            <button onClick={handleUpload} disabled={isLoading} className="flex-shrink-0 h-14 px-8 bg-black text-white rounded-2xl text-xs font-black uppercase tracking-widest flex items-center gap-2 hover:bg-zinc-800 disabled:opacity-50 shadow-lg shadow-black/20">
              {isLoading ? <Loader2 className="animate-spin" /> : <><UploadCloud size={16} /> Upload Dataset</>}
            </button>
          </div>

          {logs.length > 0 && (
            <div className="p-4 bg-zinc-900 text-white rounded-2xl h-64 overflow-y-auto font-mono text-xs">
              <div className="flex items-center gap-2 border-b border-zinc-700 pb-2 mb-2 sticky top-0 bg-zinc-900">
                <Terminal size={14} className="text-green-400" />
                <p className="font-bold text-slate-300">Live Ingestion Log</p>
              </div>
              {logs.map((log, i) => (
                <p key={i} className="whitespace-pre-wrap animate-in fade-in">{log}</p>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
