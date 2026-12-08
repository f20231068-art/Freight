import type { ReactNode } from "react";

/** Just enough Markdown for the rules documents: headings, paragraphs, lists, tables, bold and
 * links. Built as React elements, so nothing in the text can run as HTML. */

function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const pattern = /\*\*(.+?)\*\*|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g;
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    if (match[1] !== undefined) parts.push(<strong key={match.index}>{match[1]}</strong>);
    else
      parts.push(
        <a key={match.index} href={match[3]} target="_blank" rel="noopener noreferrer" className="text-interstate underline underline-offset-2">
          {match[2]}
        </a>,
      );
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

const cells = (row: string) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

export function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    const heading = line.match(/^(#{1,3})\s+(.*)$/);
    if (heading) {
      const level = heading[1].length;
      const style = level === 1 ? "hidden" : level === 2 ? "mt-6 text-section font-bold" : "mt-4 text-body font-bold";
      const Tag = level === 2 ? "h2" : "h3";
      blocks.push(
        <Tag key={i} className={style}>
          {inline(heading[2])}
        </Tag>,
      );
      i++;
      continue;
    }
    if (line.trim().startsWith("|")) {
      const rows: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(lines[i++]);
      const [head, , ...body] = rows;
      blocks.push(
        <div key={i} className="mt-2 overflow-x-auto">
          <table className="w-full border-collapse text-body">
            <thead>
              <tr className="border-b border-rule text-left text-meta text-slate">
                {cells(head).map((c, n) => (
                  <th key={n} scope="col" className="py-1.5 pr-4 font-semibold">
                    {inline(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((row, r) => (
                <tr key={r} className="border-b border-rule align-top last:border-0">
                  {cells(row).map((c, n) => (
                    <td key={n} className="py-1.5 pr-4">
                      {inline(c)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (/^\s*(-|\d+\.)\s/.test(line)) {
      const ordered = /^\s*\d+\./.test(line);
      const items: string[] = [];
      while (i < lines.length && lines[i].trim() && !lines[i].trim().startsWith("|") && !/^#/.test(lines[i])) {
        if (/^\s*(-|\d+\.)\s/.test(lines[i])) items.push(lines[i].replace(/^\s*(-|\d+\.)\s+/, ""));
        else items[items.length - 1] += ` ${lines[i].trim()}`;
        i++;
      }
      const List = ordered ? "ol" : "ul";
      blocks.push(
        <List key={i} className={`mt-2 space-y-1 pl-5 ${ordered ? "list-decimal" : "list-disc"}`}>
          {items.map((item, n) => (
            <li key={n}>{inline(item)}</li>
          ))}
        </List>,
      );
      continue;
    }
    const paragraph: string[] = [lines[i++].trim()]; // always moves on, whatever the line is
    while (i < lines.length && lines[i].trim() && !/^(#|\||\s*-\s|\s*\d+\.\s)/.test(lines[i])) paragraph.push(lines[i++].trim());
    blocks.push(
      <p key={i} className="mt-2">
        {inline(paragraph.join(" "))}
      </p>,
    );
  }
  return <div className="max-w-[78ch] text-body leading-relaxed">{blocks}</div>;
}
