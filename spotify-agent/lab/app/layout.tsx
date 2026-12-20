import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'Spotify Agent Lab', description: 'Proyecto guiado para construir, evaluar y mejorar tu agente de recomendaciones musicales.', icons: {icon:'/favicon.svg'} };
export default function RootLayout({children}: Readonly<{children: React.ReactNode}>) { return <html lang="es"><body>{children}</body></html>; }
