import { Alert, Card } from 'antd';
import { useEffect, useState } from 'react';
import { Button, PageShell } from '@/components';
import { ThemedLogo } from '@/components/layout/ThemedLogo';
import { useAuth } from '@/context/AuthContext';
import { useConnectApp } from '@/features/auth/hooks';
import { forgetPlace } from '@/lib/afterLogin';
import { errorMessage } from '@/utils/notifyApiError';

const MAY: Record<string, string[]> = {
  browser: [
    'See the credentials you see, and fill in their passwords when you ask it to',
    'Add passwords to your own folder',
  ],
  desktop: ['See the credentials you see, and open sessions with them', 'Show a password you have access to'],
};

/**
 * Where a browser extension or desktop client sends the person to agree. What it asks for stands
 * after the #, so it reaches no server log. The server decides whether it knows the app.
 */
export default function ConnectApp() {
  const { user } = useAuth();
  const { mutateAsync: connect, isPending } = useConnectApp();
  const [asked] = useState(() => Object.fromEntries(new URLSearchParams(window.location.hash.slice(1))));
  const [problem, setProblem] = useState('');
  const [done, setDone] = useState(false);
  useEffect(forgetPlace, []);
  const may = MAY[asked.kind ?? ''];
  const complete = !!may && !!asked.name && !!asked.challenge && !!asked.redirect;

  const agree = async () => {
    setProblem('');
    try {
      const { kind, name, challenge, redirect } = asked as Record<'kind' | 'name' | 'challenge' | 'redirect', string>;
      const code = await connect({ kind, name, challenge, redirect });
      setDone(true);
      window.location.replace(`${redirect}?${new URLSearchParams({ code, state: asked.state ?? '' })}`);
    } catch (e) {
      setProblem(errorMessage(e));
    }
  };

  return (
    <PageShell bare className="flex min-h-screen items-center justify-center p-4">
      <Card className="w-full max-w-md">
        <div className="mb-4 flex justify-center">
          <ThemedLogo className="h-20 w-auto" />
        </div>
        {!complete ? (
          <Alert type="error" showIcon title="This link is not complete. Start again from the app." />
        ) : done ? (
          <Alert type="success" showIcon title="Connected. You can close this window." />
        ) : (
          <>
            <h1 className="mb-1 text-lg font-semibold">Connect “{asked.name}”?</h1>
            <p className="mb-3">
              It will use PAMX as <b>{user?.username}</b>. It can:
            </p>
            <ul className="mb-3 list-disc pl-5">
              {may.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
            <p className="mb-4 text-xs opacity-70">
              Only go on if you started this yourself, just now. You can disconnect it under Security at any time.
            </p>
            {problem && <Alert className="!mb-3" type="error" showIcon title={problem} />}
            <div className="flex justify-end gap-2">
              <Button variant="admin" onClick={() => window.close()}>
                Cancel
              </Button>
              <Button variant="primary" loading={isPending} onClick={() => void agree()}>
                Connect
              </Button>
            </div>
          </>
        )}
      </Card>
    </PageShell>
  );
}
