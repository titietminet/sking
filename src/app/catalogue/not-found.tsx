import Link from "next/link";

export default function ProductNotFound() {
  return <main className="catalogue-container catalogue-empty"><h1>Ce modèle est introuvable.</h1><p>Retrouvez les références disponibles dans le catalogue.</p><Link href="/catalogue" className="catalogue-primary-link">Explorer le catalogue →</Link></main>;
}
