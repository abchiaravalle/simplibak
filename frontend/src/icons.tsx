// Minimal inline SVG icon set (stroke-based, 24x24 viewBox)
import type { SVGProps } from 'react';

const S = (p: SVGProps<SVGSVGElement>) => ({
  viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
  strokeWidth: 1.8, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, ...p,
});

export const IconGrid = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
);
export const IconCalendar = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><rect x="3" y="4.5" width="18" height="16" rx="2.5"/><path d="M3 9h18M8 2.5v4M16 2.5v4"/></svg>
);
export const IconActivity = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M22 12h-4l-3 8-6-16-3 8H2"/></svg>
);
export const IconCamera = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M14.5 4h-5L8 6.5H4a2 2 0 0 0-2 2V18a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V8.5a2 2 0 0 0-2-2h-4L14.5 4z"/><circle cx="12" cy="13" r="3.2"/></svg>
);
export const IconPlay = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)} fill="currentColor" stroke="none"><path d="M7 5v14l12-7z"/></svg>
);
export const IconDownload = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M12 3v12m0 0l-4.5-4.5M12 15l4.5-4.5M4 19h16"/></svg>
);
export const IconBack = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M15 18l-6-6 6-6"/></svg>
);
export const IconChevL = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M15 18l-6-6 6-6"/></svg>
);
export const IconChevR = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M9 18l6-6-6-6"/></svg>
);
export const IconFilm = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/></svg>
);
export const IconDatabase = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6M4 11.5v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6"/></svg>
);
export const IconClock = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>
);
export const IconRefresh = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M21 12a9 9 0 1 1-2.64-6.36M21 4v4h-4"/></svg>
);
export const IconSearch = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg>
);
export const IconHardDrive = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><rect x="2" y="13" width="20" height="8" rx="2"/><path d="M5.5 5.5L2 13h20l-3.5-7.5a2 2 0 0 0-1.8-1.1H7.3a2 2 0 0 0-1.8 1.1z"/><circle cx="6.5" cy="17" r="0.6" fill="currentColor"/></svg>
);
export const IconShield = (p: SVGProps<SVGSVGElement>) => (
  <svg {...S(p)}><path d="M12 2L4 5v6c0 5 3.4 8.6 8 11 4.6-2.4 8-6 8-11V5l-8-3z"/></svg>
);
