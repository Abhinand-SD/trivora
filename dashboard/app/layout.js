import { Schibsted_Grotesk } from "next/font/google";
import "./globals.css";

const font = Schibsted_Grotesk({ subsets: ["latin"], display: "swap" });
export const metadata = { title: "Trivora" };
export default function Root({ children }) {
  return <html lang="en"><body className={font.className}>{children}</body></html>;
}
