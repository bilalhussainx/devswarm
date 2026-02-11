import Navbar from "@/components/layout/Navbar";

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col min-h-screen bg-dashboard-gradient">
      <Navbar />
      <main className="flex-1">{children}</main>
    </div>
  );
}
