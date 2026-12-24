import { Input } from 'antd';
import { useEffect, useMemo, useState } from 'react';
import { typedLines, type TypedLine } from '@/features/sessions/typedKeys';

const clock = (ms: number) => {
  const s = Math.floor(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

/** What was typed, below the replay; a line leads to its moment. Nothing where keys were not kept. */
export function TypedKeys({ recording, onPick }: { recording: Blob; onPick: (ms: number) => void }) {
  const [lines, setLines] = useState<TypedLine[]>([]);
  const [search, setSearch] = useState('');

  useEffect(() => {
    let gone = false;
    setLines([]);
    recording
      .text()
      .then((text) => !gone && setLines(typedLines(text)))
      .catch(() => undefined); // too large for this browser: the replay still works
    return () => {
      gone = true;
    };
  }, [recording]);

  const shown = useMemo(
    () => lines.filter((l) => l.text.toLowerCase().includes(search.trim().toLowerCase())),
    [lines, search],
  );

  if (lines.length === 0) return null;
  return (
    <section className="mt-4" aria-label="Keys typed">
      <div className="mb-2 flex items-center justify-between gap-3">
        <span className="text-xs font-semibold">Keys typed ({lines.length} lines)</span>
        <Input
          allowClear
          size="small"
          className="!w-56"
          placeholder="Find in what was typed"
          aria-label="Find in what was typed"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      <ol className="m-0 max-h-60 list-none overflow-y-auto p-0">
        {shown.map((l) => (
          <li key={`${l.at}-${l.text}`}>
            <button
              type="button"
              className="flex w-full cursor-pointer gap-3 border-0 bg-transparent px-1 py-0.5 text-left text-xs text-inherit hover:underline"
              onClick={() => onPick(l.at)}
            >
              <span className="w-12 shrink-0 tabular-nums opacity-70">{clock(l.at)}</span>
              <span className="whitespace-pre-wrap break-all font-mono">{l.text}</span>
            </button>
          </li>
        ))}
        {shown.length === 0 && <li className="px-1 text-xs opacity-70">Nothing found</li>}
      </ol>
    </section>
  );
}

export default TypedKeys;
