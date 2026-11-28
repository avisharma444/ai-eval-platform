// The evaluation API. Override with VITE_API_URL when developing against a local backend:
//   VITE_API_URL=http://127.0.0.1:8000 npm run dev
// The default is the deployed service, so a build needs no environment at all.
export const API_URL: string =
  (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ||
  "https://ai-eval-api-y9jf.onrender.com";
