import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // This computer only. Use `bun run dev --host 0.0.0.0` to open it to the network.
    host: '127.0.0.1',
    port: 3000,
  },
});
