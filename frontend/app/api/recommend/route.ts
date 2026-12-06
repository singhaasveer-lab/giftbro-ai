import { NextResponse } from "next/server";

// Retired before public launch. The old catalogue demo saved recipient details to the legacy database with no account and no consent,
// so this route no longer reads the request or contacts the API. The earlier code is in version history and the source backups.
const gone = () => NextResponse.json({ detail: "This feature has been retired.", code: "gone" }, { status: 410, headers: { "cache-control": "no-store" } });

export { gone as GET, gone as POST, gone as PUT, gone as PATCH, gone as DELETE };
