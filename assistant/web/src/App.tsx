import { useEffect, useState } from "react";

async function readVersion(): Promise<string> {
  const response = await fetch("/api/version");
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const body: { version: string } = await response.json();
  return body.version;
}

export function App() {
  const [line, setLine] = useState("");

  useEffect(() => {
    readVersion().then(
      (version) => setLine(`Version ${version}`),
      () => setLine("Version unavailable"),
    );
  }, []);

  return (
    <main>
      <h1>Trading Assistant</h1>
      <p>{line}</p>
    </main>
  );
}
