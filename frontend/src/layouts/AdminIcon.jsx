const paths = {
  dashboard: 'M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z',
  calendar:'M3 6h18v15H3zM7 3v6m10-6v6M3 11h18', booking:'M5 3h14v18H5zm4 9 2 2 4-4',
  users:'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-4M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm8-8a4 4 0 0 1 0 8',
  scissors:'M6 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm0 12a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm2-13 13 13M8 16 21 3',
  clock:'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zm0-16v6l4 2',
  contact:'M5 3h14v18H5zm7 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6zm-4 6a4 4 0 0 1 8 0',
  chart:'M3 3v18h18M7 16v-4m5 4V7m5 9v-7', settings:'M4 7h16M4 12h16M4 17h16M8 5v4m8 1v4m-6 1v4',
  user:'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-7 10v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2',
  building:'M4 21V3h12v18m4 0V10h-4M8 7h4m-4 4h4m-4 4h4M2 21h20', channel:'M4 12a8 8 0 1 1 16 0 8 8 0 0 1-12 7l-4 1 1-4a8 8 0 0 1-1-4zM9 9l6 6',
  card:'M3 5h18v14H3zm0 5h18', activity:'M2 12h5l3-8 4 16 3-8h5', message:'M3 4h18v13H9l-6 4zM7 9h10m-10 4h7',
  shield:'M12 2 3 6v6c0 5 4 8 9 10 5-2 9-5 9-10V6zm-4 10 3 3 5-6', logout:'M10 4H4v16h6m-1-8h12m-4-4 4 4-4 4',
  arrow:'M9 18l6-6-6-6', refresh:'M20 7v5h-5M4 17v-5h5m-4-2a8 8 0 0 1 15-2m-1 6a8 8 0 0 1-15 2',
};
export default function AdminIcon({name}) {return <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name] || paths.dashboard}/></svg>}
