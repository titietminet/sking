import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "sking — Trouvez votre ligne",
  description: "Ski alpin, ski de randonnée et snowboard. Trouvez le matériel adapté à votre pratique.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="fr"><body>{children}</body></html>;
}
