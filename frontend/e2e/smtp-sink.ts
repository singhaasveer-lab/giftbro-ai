import net from "node:net";

/** A minimal SMTP server that records messages instead of delivering them. Used only by the tests: it listens on loopback. */
export type Captured = { from: string; to: string[]; data: string };

export function startSmtpSink(port: number): Promise<{ messages: Captured[]; close: () => Promise<void> }> {
  const messages: Captured[] = [];
  const sockets = new Set<net.Socket>();
  const server = net.createServer((sock) => {
    sockets.add(sock);
    sock.on("close", () => sockets.delete(sock));
    sock.on("error", () => undefined);
    let buf = "";
    let cur: Captured | null = null;
    let inData = false;
    const say = (line: string) => sock.write(line + "\r\n");
    say("220 sink ESMTP ready");
    sock.on("data", (chunk) => {
      buf += chunk.toString("utf8");
      for (;;) {
        if (inData) {
          const end = buf.indexOf("\r\n.\r\n");
          if (end < 0) return;
          cur!.data = buf.slice(0, end);
          buf = buf.slice(end + 5);
          messages.push(cur!);
          cur = null;
          inData = false;
          say("250 queued");
          continue;
        }
        const nl = buf.indexOf("\r\n");
        if (nl < 0) return;
        const line = buf.slice(0, nl);
        buf = buf.slice(nl + 2);
        const cmd = line.slice(0, 4).toUpperCase();
        if (cmd === "EHLO") { sock.write("250-sink\r\n250 8BITMIME\r\n"); }
        else if (cmd === "HELO") say("250 sink");
        else if (cmd === "MAIL") { cur = { from: line.slice(10).replace(/[<>]/g, "").split(">")[0], to: [], data: "" }; say("250 ok"); }
        else if (cmd === "RCPT") { cur?.to.push(line.slice(8).replace(/[<>]/g, "")); say("250 ok"); }
        else if (cmd === "DATA") { inData = true; say("354 end with ."); }
        else if (cmd === "RSET") say("250 ok");
        else if (cmd === "NOOP") say("250 ok");
        else if (cmd === "QUIT") { say("221 bye"); sock.end(); return; }
        else say("502 not implemented");
      }
    });
  });
  return new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () =>
      resolve({
        messages,
        close: () => new Promise<void>((r) => { for (const s of sockets) s.destroy(); server.close(() => r()); }),
      }),
    );
  });
}

/** Undo quoted-printable soft line breaks and escapes so a link can be read out of the raw message. */
export function decodeBody(raw: string): string {
  const body = raw.slice(raw.indexOf("\r\n\r\n") + 4);
  return body.replace(/=\r\n/g, "").replace(/=([0-9A-F]{2})/g, (_, h) => String.fromCharCode(parseInt(h, 16)));
}
