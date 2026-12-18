import React, { useMemo } from 'react';
import { getSummaryData, getAccountsData } from './data/mockData';
import { PeriodDays } from './types';
import dashboardSource from '../dashboard/dist/index.js?raw';

export function App() {
  const PluginPage = useMemo<React.ComponentType | null>(() => {
    let registeredPage: React.ComponentType | null = null;
    const w = window as unknown as Record<string, unknown>;

    w.__HERMES_PLUGIN_SDK__ = {
      React,
      fetchJSON: async (url: string) => {
        const match = url.match(/days=(\d+)/);
        const days = (match ? Number(match[1]) : 30) as PeriodDays;
        if (url.includes('/summary')) {
          return getSummaryData(days === 7 || days === 30 || days === 90 ? days : 30);
        }
        return getAccountsData();
      }
    };

    w.__HERMES_PLUGINS__ = {
      register: (_id: string, component: React.ComponentType) => {
        registeredPage = component;
      },
      registerSlot: () => {}
    };

    new Function(dashboardSource)();
    return registeredPage;
  }, []);

  return (
    <>
      <aside className="px-5 pt-3 text-xs text-[var(--ui-text-secondary)]">
        Usage+ 미리보기 · 예시 데이터
      </aside>
      {PluginPage ? <PluginPage /> : <p role="alert">Usage+ 화면을 불러오지 못했습니다.</p>}
    </>
  );
}

export default App;
