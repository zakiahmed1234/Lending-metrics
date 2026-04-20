'use client';

import React, { useState, useEffect } from 'react';
import { useSearchParams, useRouter } from 'next/navigation';
import { Loader2, TableIcon, ChevronLeft, FileText } from 'lucide-react';

const PRESET_FILES = ['borrowers', 'loans', 'actual_payments', 'scheduled_repayments', 'collateral', 'collateral_valuation'];

export default function ViewPresetPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const preset = searchParams.get('preset');
  
  const [activeFile, setActiveFile] = useState('');
  const [previewData, setPreviewData] = useState<{ headers: string[], data: any[][] } | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const fetchPreview = async (type: string) => {
    if (!preset) return;
    setIsLoading(true);
    setActiveFile(type);
    try {
      const res = await fetch(`/api/preset-preview?preset=${preset}&type=${type}`);
      const data = await res.json();
      if (res.ok) {
        setPreviewData(data);
      } else {
        throw new Error(data.error || 'Failed to load data');
      }
    } catch (e: any) {
      alert(e.message);
      setPreviewData(null);
    } finally {
      setIsLoading(false);
    }
  };

  // Fetch the first file on component mount
  useEffect(() => {
    fetchPreview(PRESET_FILES[0]);
  }, [preset]);

  return (
    <div className="max-w-7xl mx-auto py-12 px-6 font-sans">
      <header className="mb-10">
        <button onClick={() => router.back()} className="flex items-center gap-2 text-sm font-bold text-slate-500 hover:text-black transition-all">
          <ChevronLeft size={18} />
          Back to Ingestion
        </button>
        <div className="mt-4">
          <h1 className="text-3xl font-black uppercase tracking-tight">Viewing Preset Dataset {preset}</h1>
          <p className="text-slate-400 font-medium">Select a file to preview its contents (showing top 20 rows).</p>
        </div>
      </header>

      <div className="grid grid-cols-12 gap-8">
        <div className="col-span-3">
          <div className="space-y-2">
            {PRESET_FILES.map(file => (
              <button
                key={file}
                onClick={() => fetchPreview(file)}
                className={`w-full text-left px-4 py-3 rounded-xl text-xs font-black uppercase tracking-wider transition-all border-2 flex items-center gap-3 ${
                  activeFile === file 
                    ? 'bg-black text-white border-black shadow-lg' 
                    : 'bg-white text-slate-500 border-transparent hover:bg-slate-50'
                }`}
              >
                <FileText size={16} />
                {file.replace(/_/g, ' ')}
              </button>
            ))}
          </div>
        </div>
        
        <div className="col-span-9">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden min-h-[60vh]">
            <div className="p-4 border-b bg-zinc-50/50">
              <h3 className="font-bold text-sm uppercase tracking-widest text-slate-600 flex items-center gap-2">
                <TableIcon size={16} /> {activeFile.replace(/_/g, ' ')}
              </h3>
            </div>
            <div className="overflow-auto relative">
              {isLoading ? (
                <div className="absolute inset-0 flex items-center justify-center bg-white/50">
                  <Loader2 className="animate-spin text-black" size={32} />
                </div>
              ) : previewData ? (
                <table className="w-full text-left text-xs border-collapse">
                  <thead className="sticky top-0 bg-white shadow-sm z-10">
                    <tr>
                      {previewData.headers.map(h => (
                        <th key={h} className="p-4 font-bold text-slate-400 uppercase tracking-tighter">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {previewData.data.map((row, i) => (
                      <tr key={i}>
                        {row.map((cell: any, j: number) => (
                          <td key={j} className="p-4 text-slate-700 font-medium whitespace-nowrap">{cell}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div className="p-20 text-center text-slate-400 italic">No data to display.</div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
