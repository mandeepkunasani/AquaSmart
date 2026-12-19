import ChatWidget, { type KBEntry } from "./ChatWidget";
import { post } from "../lib/api";
import { useAuth } from "../lib/auth";

const KB: KBEntry[] = [
  { k: ["what is aquasmart", "about", "aquasmart", "overview", "platform"], a: "AquaSmart is an AI + IoT platform for fish and shrimp farms. It brings together live water-quality monitoring, dissolved-oxygen (DO) forecasting, automatic aerator control with local fail-safes, CCTV, alerts, nearby services, technician and lab workflows, reports and an AI assistant." },
  { k: ["features", "what can it do", "modules", "services offered"], a: "Main features:\n• Water quality monitoring (DO, pH, temperature, ammonia, salinity, turbidity)\n• DO prediction and risk alerts\n• Automatic aerators with on-device safety\n• Fish and shrimp health screening\n• Underwater video and ROV inspections\n• CCTV and IoT device management\n• Feeding, mortality, reports\n• Nearby feed shops, technicians, labs and experts" },
  { k: ["login", "sign in", "log in", "account", "password"], a: "Use the Sign in page with your email and password. New farmers can create an account on the Register page.", link: { to: "/login", label: "Go to sign in" } },
  { k: ["register", "sign up", "create account", "new user", "join"], a: "Farmers can create a free account on the Register page.", link: { to: "/register", label: "Create an account" } },
  { k: ["forgot password", "reset password", "forgot"], a: "Use Forgot password on the sign-in page to get a reset link.", link: { to: "/forgot-password", label: "Reset password" } },
  { k: ["dissolved oxygen", "do", "oxygen", "do prediction", "do monitoring"], a: "AquaSmart tracks dissolved oxygen in every pond and forecasts the next hours with ML models. When DO risk rises it alerts you and can start aerators early.", link: { to: "/do", label: "Open DO monitoring" } },
  { k: ["water quality", "ph", "temperature", "ammonia", "salinity", "turbidity", "sensor", "reading"], a: "Water Quality Monitoring shows live readings from each tank's sensors with charts and safe ranges. Old values are marked STALE, never shown as live.", link: { to: "/water-quality", label: "Open water quality" } },
  { k: ["aerator", "aeration", "motor"], a: "Each aerator is controlled on its own. The safety logic runs on the ESP32 itself, so it keeps working offline. The ML model can only start an aerator earlier; it never turns one off.", link: { to: "/aerators", label: "Open aerators" } },
  { k: ["fish disease", "shrimp disease", "health", "screening", "disease", "sick"], a: "Fish and Shrimp Health Screening lets you upload photos. Results are shown as possible conditions, never a diagnosis; please confirm with a lab or expert.", link: { to: "/screening/fish", label: "Fish screening" } },
  { k: ["cctv", "camera", "video", "esp32 cam"], a: "CCTV Monitoring and Camera Management show your ESP32-CAM and other cameras per pond.", link: { to: "/cctv", label: "Open CCTV" } },
  { k: ["underwater", "rov", "inspection"], a: "Underwater Intelligence lets you upload pond videos for inspection and manage ROVs.", link: { to: "/underwater", label: "Open underwater" } },
  { k: ["iot", "device", "esp32", "mqtt", "hardware"], a: "Devices connect over MQTT or a REST API with a separate key for each device. Manage them under IoT Device Management.", link: { to: "/devices", label: "Open devices" } },
  { k: ["alert", "notification", "warning", "alarm"], a: "Alerts and Notifications list every warning, such as low DO or a stale sensor, with its severity and time.", link: { to: "/alerts", label: "Open alerts" } },
  { k: ["feed", "feeding"], a: "Feeding Management records feed given per tank so you can track usage and costs.", link: { to: "/feeding", label: "Open feeding" } },
  { k: ["mortality", "dead fish", "death"], a: "Mortality Records let you log losses per tank to spot patterns early.", link: { to: "/mortality", label: "Open mortality" } },
  { k: ["report", "analytics", "export", "pdf"], a: "Reports and Analytics summarise your farm's readings, alerts and operations, ready to download.", link: { to: "/reports", label: "Open reports" } },
  { k: ["nearby", "feed shop", "technician", "laboratory", "lab", "expert", "supplier", "medicine"], a: "The Services section lists nearby feed shops, technicians, laboratories, medicine centres and aquaculture experts, marked Verified or Unverified.", link: { to: "/nearby/technician", label: "Find technicians" } },
  { k: ["farm", "pond", "tank", "add tank", "add farm"], a: "Add your farms under My Farms, then ponds and tanks under Pond and Tank Management. Each tank gets its own sensors and DO tracking.", link: { to: "/farms", label: "Open my farms" } },
  { k: ["ai assistant", "ask my data", "chat with data"], a: "Signed-in farmers can also ask me about their own ponds, like \"latest DO in fish tank\". For full answers with tables, open the AI Assistant page.", link: { to: "/assistant", label: "Open AI Assistant" } },
  { k: ["machine learning", "ml", "model", "ai model", "dataset", "training"], a: "AquaSmart uses scikit-learn models (Random Forest, Gradient Boosting) for DO forecasting. Datasets and the model registry are admin-only. Current baselines were evaluated on synthetic data only." },
  { k: ["simulated", "demo", "real data", "fake"], a: "In demo mode all data is clearly labelled SIMULATED in the app and in reports, so it is never mistaken for real readings." },
  { k: ["technology", "tech stack", "built with", "stack"], a: "Frontend: React, TypeScript, Tailwind, Recharts, Leaflet maps. Backend: Python FastAPI, SQLAlchemy, MQTT bridge. Database: PostgreSQL. AI/ML: scikit-learn. IoT: ESP32 and ESP32-CAM." },
  { k: ["roles", "admin", "technician role", "farmer role", "who can use"], a: "There are three roles: farmers see only their own farms, technicians see only farms assigned to them, and admins manage users, devices, datasets and models." },
  { k: ["mobile", "phone", "responsive"], a: "AquaSmart works on laptop and mobile browsers." },
  { k: ["who made", "developer", "developed by", "creator", "contact", "support"], a: "AquaSmart was developed by Mandeep Kunasani." },
  { k: ["hi", "hello", "hey", "namaste"], a: "Hello! Ask me about AquaSmart's features, ponds, DO, aerators, alerts or how to get started." },
  { k: ["thanks", "thank you", "ok"], a: "You're welcome! Anything else about your farm?" },
];

export default function AquaBot() {
  const { user } = useAuth();
  const fallback = user?.role === "farmer"
    ? async (q: string) => (await post<{ answer: string }>("/api/assistant", { message: q })).answer || null
    : undefined;
  return (
    <ChatWidget name="AquaSmart Assistant" tagline="Ask about ponds, water quality and features" kb={KB} fallback={fallback}
      welcome="Hi! I'm the AquaSmart assistant. Ask me anything about the platform, or about your ponds once you're signed in."
      suggestions={["What is AquaSmart?", "Features", "DO prediction", "Aerators", "How do I sign up?"]}
      theme={{ header: "bg-gradient-to-br from-ocean-800 to-teal-500", accent: "bg-ocean-800", accentText: "text-white", soft: "bg-teal-50 text-ocean-800", ring: "hover:bg-teal-50" }}
      credit="Developed by Mandeep Kunasani" />
  );
}
