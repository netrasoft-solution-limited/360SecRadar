import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig({
  /**
   * The portal is served from a sub-path, so its asset URLs must carry it.
   * Left at the default '/', index.html asks for `/assets/index-….js`, which
   * matches no portal route at the edge and falls through to the apex
   * redirect — the browser is handed HTML where it expected JavaScript and the
   * page never boots. Caddy strips this prefix again with `handle_path`, so
   * the files still live at the volume root.
   */
  base: '/portal/',
  plugins: [react()],
  server: {
    proxy: {
      /**
       * `npm run dev` talks to the Django portal process on this machine,
       * which is what `scripts/dev-env.sh` and PORTAL_TRUSTED_ORIGINS are
       * already set up for. It used to point at a Render host that no longer
       * serves this app, so the dev server silently ran against a dead
       * backend — every request failed in a way that looked like a frontend
       * bug.
       *
       * Set VITE_API_TARGET to aim somewhere else for an afternoon:
       *   VITE_API_TARGET=https://geo.omnialta.com npm run dev
       *
       * `changeOrigin` rewrites the Host header to match the target, which
       * Django's ALLOWED_HOSTS requires; the CSRF check reads Origin instead,
       * so the target must also trust http://localhost:5173.
       */
      '/portal/api': {
        target: process.env.VITE_API_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: true
      }
    }
  }
})
