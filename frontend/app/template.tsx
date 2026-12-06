import { PageTransition } from "@/components/motion/shell";

// template.tsx remounts on every navigation, which replays the enter transition.
export default function Template({ children }: { children: React.ReactNode }) {
  return <PageTransition>{children}</PageTransition>;
}
