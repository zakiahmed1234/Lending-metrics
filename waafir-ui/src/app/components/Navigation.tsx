'use client';

import React from 'react';
import { useRouter } from 'next/navigation';
import { BarChart3, Table as TableIcon, LayoutDashboard, Home } from 'lucide-react';

interface NavigationProps {
  lenderId: string | null;
  activePath: 'loans' | 'delinquency' | 'dashboard';
}

export default function Navigation({ lenderId, activePath }: NavigationProps) {
  const router = useRouter();

  const navItems = [
    { name: 'Loan Explorer', path: 'loans', icon: BarChart3 },
    { name: 'Delinquency Table', path: 'delinquency', icon: TableIcon },
    { name: 'Analytics Dashboard', path: 'dashboard', icon: LayoutDashboard },
  ];

  if (!lenderId) return null;

  return (
    <nav className="mb-12 flex justify-between items-center bg-white p-2 rounded-2xl border border-slate-200 shadow-sm">
      <div className="flex gap-2">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = activePath === item.path;
          return (
            <button
              key={item.path}
              onClick={() => router.push(`/${item.path}?lenderId=${lenderId}`)}
              className={`flex items-center gap-2 px-6 py-3 rounded-xl text-xs font-black uppercase tracking-tight transition-all ${
                isActive
                  ? 'bg-black text-white shadow-lg'
                  : 'text-slate-400 hover:text-black hover:bg-slate-50'
              }`}
            >
              <Icon size={16} /> {item.name}
            </button>
          );
        })}
      </div>
      <button
        onClick={() => router.push('/')}
        className="px-6 py-3 text-xs font-black text-slate-400 hover:text-black flex items-center gap-2 transition-colors"
      >
        <Home size={16} /> EXIT
      </button>
    </nav>
  );
}
