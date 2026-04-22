'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Loader2, Database, ChevronRight, Building2 } from 'lucide-react';

export default function LenderCreationPage() {
  const [lenderName, setLenderName] = useState('Waafir Demo Corp');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  const router = useRouter();

  const handleCreateLender = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError('');

    try {
      const res = await fetch('/api/pipeline', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action: 'create-lender',
          payload: {
            lender_name: lenderName,
            // Generate a random UUID on the fly for simplicity
            startup_id: typeof crypto !== 'undefined' ? crypto.randomUUID() : '',
            country: 'KE', // Default country for demo
          }
        }),
      });

      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.error || 'Failed to create lender profile.');
      }

      // Redirect to the ingest page with lender details in query params
      const { resource_id, data: { lender_api_key } } = data;
      router.push(`/ingest?lenderId=${resource_id}&apiKey=${encodeURIComponent(lender_api_key)}`);

    } catch (err: any) {
      setError(err.message);
      setIsLoading(false);
    }
  };

  return (
    <div className="flex items-center justify-center min-h-screen bg-neutral-50 font-sans">
      <div className="w-full max-w-md">
        <form 
          onSubmit={handleCreateLender}
          className="bg-white p-10 rounded-3xl border border-slate-200 shadow-xl shadow-slate-200/50 space-y-8"
        >
          <div className="flex items-center gap-4 border-b border-slate-100 pb-6">
            <div className="p-3 bg-zinc-100 rounded-2xl text-black">
              <Database size={32} />
            </div>
            <div>
              <h1 className="text-xl font-black uppercase">Waafir Engine</h1>
              <p className="text-slate-400 text-xs font-medium">Create a profile to begin data ingestion.</p>
            </div>
          </div>

          <div className="space-y-2">
            <label htmlFor="company-name" className="text-[10px] font-black text-slate-400 uppercase tracking-widest ml-1">
              Company Name
            </label>
            <div className="relative">
              <Building2 className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-300" size={18} />
              <input
                id="company-name"
                value={lenderName}
                onChange={(e) => setLenderName(e.target.value)}
                className="w-full bg-slate-50 border-2 border-slate-100 rounded-2xl p-4 pl-12 text-sm font-bold outline-none focus:border-black transition-all"
                required
              />
            </div>
          </div>
          
          {error && <p className="text-xs text-red-500 bg-red-50 p-3 rounded-lg">{error}</p>}

          <button 
            type="submit"
            disabled={isLoading}
            className="w-full bg-black text-white py-5 rounded-2xl text-sm font-black flex items-center justify-center gap-3 hover:bg-zinc-800 transition-all shadow-lg shadow-black/20 active:scale-[0.98] disabled:opacity-50"
          >
            {isLoading ? <Loader2 className="animate-spin" /> : <>CONTINUE TO UPLOAD <ChevronRight size={18} /></>}
          </button>
        </form>
      </div>
    </div>
  );
}
