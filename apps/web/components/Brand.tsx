import Link from "next/link";
import { FileSearch } from "lucide-react";

export default function Brand({ href = "/", dark = false }: { href?: string; dark?: boolean }) {
  return (
    <Link href={href} className="flex items-center gap-2.5">
      <span className={`grid h-8 w-8 place-items-center rounded-lg ${dark ? "bg-white text-navy" : "bg-navy text-white"}`}>
        <FileSearch size={17} strokeWidth={2.2} />
      </span>
      <span className={`text-[15px] font-semibold tracking-tight ${dark ? "text-white" : "text-ink"}`}>
        AI DocSense
      </span>
    </Link>
  );
}
