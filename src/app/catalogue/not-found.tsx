import Link from "next/link";

export default function ProductNotFound() {
  return <main className="site-shell catalogue-empty"><h1>Ce modèle est introuvable</h1><Link href="/catalogue" className="button">Explorer le catalogue →</Link></main>;
}
