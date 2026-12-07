import { Construction } from "lucide-react";
import { Link } from "react-router-dom";

export function NotBuilt({ title }: { title: string }) {
  return (
    <div className="px-5 py-5">
      <h1 className="text-[20px] font-bold">{title}</h1>
      <div className="panel mt-4 flex flex-col items-start gap-3 p-6">
        <Construction size={20} strokeWidth={1.75} className="text-slate" aria-hidden />
        <p>This screen is not built yet.</p>
        <Link to="/" className="btn">
          Back to Inbox
        </Link>
      </div>
    </div>
  );
}
