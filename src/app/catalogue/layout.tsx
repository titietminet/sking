import Link from "next/link";
import "./catalogue.css";

export default function CatalogueLayout({ children }: { children: React.ReactNode }) {
  return <>
    <header className="site-header"><div className="site-shell">
      <Link href="/" className="wordmark" aria-label="sking, accueil">sking<span>.</span></Link>
      <nav aria-label="Navigation principale"><Link href="/">Ma sélection</Link><Link href="/catalogue" aria-current="page">Catalogue</Link></nav>
    </div></header>
    {children}
    <footer className="site-footer"><div className="site-shell"><span>sking.</span><p>Caractéristiques issues des catalogues fabricants.</p><Link href="/">Ma sélection ↗</Link></div></footer>
  </>;
}
