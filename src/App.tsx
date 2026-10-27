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

  return PluginPage ? <PluginPage /> : null;
}

export default App;
