export interface Farm {
  id: string; code: string; owner_id: string; owner_name: string; name: string; address: string; state: string; district: string; village: string;
  acreage: number; num_ponds: number; species_cultivated: string; photos: string[]; latitude: number | null; longitude: number | null;
  gps_accuracy_m: number | null; location_captured_at: string | null; location_method: string | null; is_demo: boolean; created_at: string; tank_count: number;
}
export interface Tank {
  id: string; code: string; farm_id: string; farm_code: string; farm_name: string; name: string; species_profile_id: string; species_name: string;
  species_group: "Fish" | "Shrimp"; profile_name: string; length_m: number; width_m: number; depth_m: number; area_m2: number; volume_m3: number;
  stocking_date: string | null; stocking_quantity: number; current_population: number; avg_weight_g: number | null; status: string;
  culture_age_days: number | null; risk_level: string | null; last_reading_at: string | null; sensor_count: number; aerator_count: number;
  camera_count: number; is_demo: boolean; threshold_overrides: Record<string, unknown>;
}
export interface Profile { id: string; key: string; name: string; group: string; culture_type: string; thresholds: Record<string, { low?: number[]; high?: number[] }>; control: Record<string, number>; notes: string }
export interface Fresh { state: "live" | "stale" | "no_data"; age_seconds: number | null; message: string }
export interface Reading { ts: string; dissolved_oxygen: number | null; ph: number | null; temperature: number | null; turbidity: number | null; salinity: number | null; ammonia: number | null; nitrite: number | null; water_level: number | null; orp: number | null; sensor_status: string; source: string; risk_level?: string | null }
export interface Prediction { id: number; tank_id: string; created_at: string; do_15: number | null; do_30: number | null; do_60: number | null; risk_level: string | null; risk_confidence: number | null; contributing: Contributing[]; recommendations: string[]; data_source: string; model_version_id: string | null }
export interface Contributing { parameter: string; label: string; value: number; unit: string; severity: string; normal_range: string }
export interface Live {
  tank: { id: string; code: string; name: string; species: string; group: string; farm_code: string };
  freshness: Fresh; reading: Reading | null; data_source: string | null; risk_level: string; contributing: Contributing[];
  parameters: { parameter: string; label: string; unit: string; value: number | null; status: string | null; thresholds?: { low?: number[]; high?: number[] } }[];
  recommendations: string[]; control: Record<string, number>;
  aerators: { id: string; code: string; name: string; state: string; mode: string; trigger: string | null; fault: string | null }[];
  devices: { id: string; device_uid: string; status: string; type: string; last_seen_at: string | null }[];
  prediction: Prediction | null;
}
export interface ModelStatus { [task: string]: { label: string; available: boolean; algorithm: string | null; model_name: string | null; version: number | null; trained_on: string | null; caveat: string; metrics_summary?: Record<string, number | null> } }
export interface Aerator {
  id: string; code: string; name: string; farm_id: string; tank_id: string; tank_code: string; tank_name: string; species_group: string; aerator_type: string;
  manufacturer: string; power_w: number; voltage: number; installed_on: string | null; controller_device_id: string | null; mode: string; state: string;
  trigger: string | null; fault: string | null; connection_status: string; predictive_enabled: boolean; schedule: { start: string; end: string }[];
  min_runtime_min: number; max_runtime_min: number; min_off_min: number; session_started_at: string | null; last_command: string | null;
  last_command_at: string | null; last_ack_at: string | null; last_comm_at: string | null; current_session_min: number; total_runtime_min_live: number;
  energy_wh_live: number; tank_do: number | null; tank_do_at: string | null; tank_do_source: string | null; is_simulated: boolean;
}
export interface Device {
  id: string; device_uid: string; name: string; device_type: string; manufacturer: string; farm_id: string; tank_id: string | null; installed_on: string | null;
  firmware_version: string; comm_method: string; status: string; is_active: boolean; last_seen_at: string | null; battery_pct: number | null; rssi_dbm: number | null;
  fault: string | null; is_simulated: boolean; has_api_key: boolean;
}
export interface Camera {
  id: string; code: string; name: string; camera_type: string; farm_id: string; tank_id: string | null; location_desc: string; address: string; stream_url: string;
  connection_method: string; installed_on: string | null; status: string; last_seen_at: string | null; device_id: string | null; is_simulated: boolean;
  last_snapshot: string | null; last_snapshot_at: string | null; live_supported: boolean;
}
export interface Alert { id: string; farm_id: string; tank_id: string | null; tank_code: string | null; farm_code: string | null; category: string; severity: string; title: string; message: string; status: string; occurrences: number; created_at: string; updated_at: string; escalated_to: string | null }
export interface Provider { id: string; category: string; name: string; contact_person: string; phone: string; email: string; address: string; state: string; district: string; latitude: number; longitude: number; operating_hours: string; details: Record<string, unknown>; verified: boolean; verification_note: string; listing_source: string; is_active: boolean; distance_km?: number; directions_url?: string; user_id?: string | null }
export interface ServiceReq {
  id: string; code: string; farmer_id: string; farm_id: string; farm_code: string; farm_name: string; farmer_name: string; farmer_mobile: string | null; tank_id: string | null;
  tank_code: string | null; device_id: string | null; aerator_id: string | null; category: string; description: string; priority: string; photos: string[];
  share_location: boolean; status: string; technician_id: string | null; technician_name: string | null; inspection_notes: string; repair_notes: string;
  outcome: string; service_photos: string[]; created_at: string; updated_at: string; location: { lat: number; lon: number; address: string; directions_url: string } | null;
  updates: { id: number; actor_role: string; status: string; note: string; ts: string }[];
}
