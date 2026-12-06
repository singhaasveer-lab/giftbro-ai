import { notFound } from "next/navigation";
import { Lab } from "./Lab";

// Developer-only component lab. It exists to verify the design foundation and returns 404 in production builds.
export default function LabPage() {
  if (process.env.NODE_ENV === "production") notFound();
  return <Lab />;
}
