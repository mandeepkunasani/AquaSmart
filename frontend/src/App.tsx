import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import AquaBot from "./components/AquaBot";
import PageFx from "./components/PageFx";
import { Spinner } from "./components/ui";
import { AuthProvider, homeFor, useAuth, type Role } from "./lib/auth";
import { Forgot, Login, Register, Reset } from "./pages/Auth";
import Dashboard from "./pages/Dashboard";
import { aliases } from "./pages/aliases";
import { AdminDashboard, Analytics, AuditLogs, FarmMap, PredictionLogs, Providers, SystemSettings, Users } from "./pages/admin/Admin";
import { Datasets, Models } from "./pages/admin/DataML";
import { Aerators, CameraManagement, CCTV, Devices, Screening } from "./pages/Equipment";
import Farms from "./pages/Farms";
import { AIIntelligence, DOMonitoring, TankDetail, WaterQuality } from "./pages/Monitoring";
import { Alerts, Feeding, Mortality, Reports } from "./pages/Operations";
import { Assistant, LabReports, Nearby, Profile, RequestList, Settings } from "./pages/Services";
import Tanks from "./pages/Tanks";
import { RovManagement } from "./pages/Rov";
import { UnderwaterDetail, UnderwaterHub } from "./pages/Underwater";

/** UI guard only — every API route enforces the same roles server-side. */
function Guard({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  if (!user) return <Navigate to="/login" replace />;
  if (!roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />;
  return <>{children}</>;
}
const F: Role[] = ["farmer"], A: Role[] = ["super_admin"], T: Role[] = ["technician"];
const ALL: Role[] = ["farmer", "technician", "super_admin"], FA: Role[] = ["farmer", "super_admin"];

function Home() {
  const { user, loading } = useAuth();
  if (loading) return <Spinner />;
  return <Navigate to={user ? homeFor(user.role) : "/login"} replace />;
}

export default function App() {
  const g = (roles: Role[], el: ReactNode) => <Guard roles={roles}>{el}</Guard>;
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} /><Route path="/register" element={<Register />} />
          <Route path="/forgot-password" element={<Forgot />} /><Route path="/reset-password" element={<Reset />} />
          <Route element={<Guard roles={ALL}><Layout /></Guard>}>
            <Route path="/" element={<Home />} />
            {/* farmer */}
            <Route path="/dashboard" element={g(F, <Dashboard />)} />
            <Route path="/assistant" element={g(F, <Assistant />)} />
            <Route path="/farms" element={g(F, <Farms />)} />
            <Route path="/tanks" element={g(FA, <Tanks />)} />
            <Route path="/tanks/:id" element={g(ALL, <TankDetail />)} />
            <Route path="/water-quality" element={g(F, <WaterQuality />)} />
            <Route path="/do" element={g(ALL, <DOMonitoring />)} />
            <Route path="/ai" element={g(F, <AIIntelligence />)} />
            <Route path="/screening/fish" element={g(ALL, <Screening group="fish" />)} />
            <Route path="/screening/shrimp" element={g(ALL, <Screening group="shrimp" />)} />
            <Route path="/aerators" element={g(F, <Aerators />)} />
            <Route path="/underwater" element={g(ALL, <UnderwaterHub />)} />
            <Route path="/underwater/:id" element={g(ALL, <UnderwaterDetail />)} />
            <Route path="/rov" element={g(ALL, <RovManagement />)} />
            <Route path="/cctv" element={g(ALL, <CCTV />)} />
            <Route path="/cameras" element={g(F, <CameraManagement />)} />
            <Route path="/devices" element={g(F, <Devices />)} />
            <Route path="/alerts" element={g(ALL, <Alerts />)} />
            <Route path="/feeding" element={g(F, <Feeding />)} />
            <Route path="/mortality" element={g(F, <Mortality />)} />
            <Route path="/reports" element={g(F, <Reports />)} />
            <Route path="/nearby/:category" element={g(F, <Nearby />)} />
            <Route path="/technician-support" element={g(F, <RequestList title="Technician Support" eyebrow="Services" canCreate />)} />
            <Route path="/lab-reports" element={g(F, <LabReports />)} />
            <Route path="/profile" element={g(ALL, <Profile />)} />
            <Route path="/settings" element={g(F, <Settings />)} />
            {/* technician */}
            <Route path="/tech/requests" element={g(T, <RequestList title="Assigned Service Requests" eyebrow="Technician portal" canCreate={false} />)} />
            <Route path="/tech/farms" element={g(T, <Farms readOnly />)} />
            <Route path="/tech/monitoring" element={g(T, <WaterQuality title="Authorized Pond Data" eyebrow="Technician portal" />)} />
            {/* admin */}
            <Route path="/admin" element={g(A, <AdminDashboard />)} />
            <Route path="/admin/analytics" element={g(A, <Analytics />)} />
            <Route path="/admin/users" element={g(A, <Users />)} />
            <Route path="/admin/farms" element={g(A, <Farms admin />)} />
            <Route path="/admin/tanks" element={g(A, <Tanks admin />)} />
            <Route path="/admin/map" element={g(A, <FarmMap />)} />
            <Route path="/admin/devices" element={g(A, <Devices admin />)} />
            <Route path="/admin/sensors" element={g(A, <Devices sensorsOnly admin />)} />
            <Route path="/admin/aerators" element={g(A, <Aerators admin />)} />
            <Route path="/admin/cameras" element={g(A, <CameraManagement admin />)} />
            <Route path="/admin/live" element={g(A, <WaterQuality title="Live Monitoring" eyebrow="Super Control Centre" />)} />
            <Route path="/admin/water-quality" element={g(A, <WaterQuality title="Water Quality Analytics" eyebrow="Super Control Centre" />)} />
            <Route path="/admin/alerts" element={g(A, <Alerts admin />)} />
            <Route path="/admin/datasets" element={g(A, <Datasets />)} />
            <Route path="/admin/models" element={g(A, <Models />)} />
            <Route path="/admin/deployments" element={g(A, <Models deployView />)} />
            <Route path="/admin/predictions" element={g(A, <PredictionLogs />)} />
            <Route path="/admin/providers/:category" element={g(A, <Providers />)} />
            <Route path="/admin/service-requests" element={g(A, <RequestList title="Service Requests" eyebrow="Service management" canCreate={false} />)} />
            <Route path="/admin/lab-samples" element={g(A, <LabReports admin />)} />
            <Route path="/admin/audit" element={g(A, <AuditLogs />)} />
            <Route path="/admin/settings" element={g(A, <SystemSettings />)} />
            {aliases}
            <Route path="*" element={<Home />} />
          </Route>
        </Routes>
        <AquaBot />
        <PageFx />
      </BrowserRouter>
    </AuthProvider>
  );
}
