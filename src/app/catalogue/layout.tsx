import Link from "next/link";
import "./catalogue.css";

export default function CatalogueLayout({ children }: { children: React.ReactNode }) {
  return <div className="catalogue-app">
    <header className="catalogue-header">
      <Link href="/" className="wordmark" aria-label="sking, accueil">sking.</Link>
      <nav aria-label="Navigation principale">
        <Link href="/catalogue" aria-current="page">Le catalogue</Link>
        <Link href="/">Trouver mon duo <span aria-hidden="true">↗</span></Link>
      </nav>
    </header>
    {children}
    <footer className="catalogue-footer"><Link href="/" className="catalogue-footer-brand">sking.</Link><span>Les caractéristiques disponibles sont issues des catalogues fabricants.</span><Link href="/">Trouver mon duo →</Link></footer>
  </div>;
}
