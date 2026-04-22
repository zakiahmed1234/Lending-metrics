'use client';

import React, { createContext, useContext, useState, useCallback } from 'react';

interface DataContextType {
  cache: Record<string, {
    loanData?: any[];
    delinquencyData?: any[];
    graphData?: Record<string, any>;
  }>;
  getLoanData: (lenderId: string) => Promise<any[]>;
  getDelinquencyData: (lenderId: string) => Promise<any[]>;
  getGraphData: (lenderId: string) => Promise<Record<string, any>>;
  clearCache: () => void;
}

const DataContext = createContext<DataContextType | undefined>(undefined);

export function DataProvider({ children }: { children: React.ReactNode }) {
  const [cache, setCache] = useState<Record<string, any>>({});

  const getLoanData = useCallback(async (lenderId: string) => {
    if (cache[lenderId]?.loanData) return cache[lenderId].loanData;

    const res = await fetch(`/api/debug-parquet?lender_id=${lenderId}`);
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    setCache(prev => ({
      ...prev,
      [lenderId]: { ...prev[lenderId], loanData: data }
    }));
    return data;
  }, [cache]);

  const getDelinquencyData = useCallback(async (lenderId: string) => {
    if (cache[lenderId]?.delinquencyData) return cache[lenderId].delinquencyData;

    const res = await fetch(`/api/delinquency?lender_id=${lenderId}`);
    const data = await res.json();
    if (data.error) throw new Error(data.error);

    setCache(prev => ({
      ...prev,
      [lenderId]: { ...prev[lenderId], delinquencyData: data }
    }));
    return data;
  }, [cache]);

  const getGraphData = useCallback(async (lenderId: string) => {
    if (cache[lenderId]?.graphData) return cache[lenderId].graphData;

    // Polling logic for graphs since they take time
    let graphData = null;
    for (let i = 0; i < 15; i++) {
      const res = await fetch(`/api/graphs?lender_id=${lenderId}`);
      if (res.ok) {
        const data = await res.json();
        if (data && !data.error) {
          graphData = data;
          break;
        }
      }
      await new Promise(r => setTimeout(r, 5000));
    }

    if (!graphData) throw new Error('Failed to fetch graphs');

    const parsed: Record<string, any> = {};
    Object.entries(graphData).forEach(([k, v]) => {
      parsed[k] = typeof v === 'string' ? JSON.parse(v) : v;
    });

    setCache(prev => ({
      ...prev,
      [lenderId]: { ...prev[lenderId], graphData: parsed }
    }));
    return parsed;
  }, [cache]);

  const clearCache = useCallback(() => setCache({}), []);

  return (
    <DataContext.Provider value={{ cache, getLoanData, getDelinquencyData, getGraphData, clearCache }}>
      {children}
    </DataContext.Provider>
  );
}

export function useData() {
  const context = useContext(DataContext);
  if (context === undefined) {
    throw new Error('useData must be used within a DataProvider');
  }
  return context;
}
