"use client";

import { useState } from "react";

export default function ProductImage({ src, name, kind, eager = false }: { src?: string; name: string; kind: string; eager?: boolean }) {
  const [failed, setFailed] = useState(false);
  return <div className={`catalogue-image ${kind === "ski" || kind === "snowboard" ? "catalogue-image--long" : ""}`}>
    {src && !failed
      ? <img src={src} alt={name} loading={eager ? "eager" : "lazy"} decoding="async" onError={() => setFailed(true)} />
      : <span className="catalogue-image-missing">Image non disponible</span>}
  </div>;
}
