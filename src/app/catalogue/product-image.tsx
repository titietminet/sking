"use client";

import { useState } from "react";

export default function ProductImage({ src, name, kind }: { src?: string; name: string; kind: string }) {
  const [failed, setFailed] = useState(false);
  return <div className={`catalogue-image ${kind === "ski" ? "catalogue-image--ski" : ""}`}>
    {src && !failed
      ? <img src={src} alt={name} loading="lazy" decoding="async" onError={() => setFailed(true)} />
      : <div className="catalogue-image-missing"><span>{kind === "ski" ? "SKIS" : "FIXATIONS"}</span><p>Image non disponible</p></div>}
  </div>;
}
