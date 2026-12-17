import { useEffect, type ReactNode } from "react";
import { CircleMarker, MapContainer, Popup, TileLayer, Tooltip, useMap, useMapEvents } from "react-leaflet";
import "leaflet/dist/leaflet.css";

export type MapPoint = { id: string; lat: number; lon: number; color?: string; label: string; popup?: ReactNode; radius?: number };

function FitTo({ points, center }: { points: MapPoint[]; center?: [number, number] }) {
  const map = useMap();
  useEffect(() => {
    if (points.length > 1) map.fitBounds(points.map((p) => [p.lat, p.lon]) as [number, number][], { padding: [40, 40], maxZoom: 14 });
    else if (center) map.setView(center, Math.max(map.getZoom(), 12));
    else if (points.length === 1) map.setView([points[0].lat, points[0].lon], 13);
  }, [JSON.stringify(points.map((p) => [p.lat, p.lon])), center?.[0], center?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

function ClickHandler({ onClick }: { onClick: (lat: number, lon: number) => void }) {
  useMapEvents({ click: (e) => onClick(e.latlng.lat, e.latlng.lng) });
  return null;
}

/** OpenStreetMap via Leaflet. Circle markers avoid bundler icon issues. */
export default function MapView({ points, height = 380, onClick, center, origin }: {
  points: MapPoint[]; height?: number; onClick?: (lat: number, lon: number) => void; center?: [number, number]; origin?: { lat: number; lon: number; label: string };
}) {
  const c: [number, number] = center ?? (points[0] ? [points[0].lat, points[0].lon] : origin ? [origin.lat, origin.lon] : [20.59, 78.96]);
  return (
    <div style={{ height }} className="overflow-hidden rounded-2xl border border-slate-200">
      <MapContainer center={c} zoom={points.length || origin ? 11 : 5} style={{ height: "100%", width: "100%" }} scrollWheelZoom>
        <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
        <FitTo points={origin ? [...points, { id: "origin", lat: origin.lat, lon: origin.lon, label: origin.label }] : points} center={center} />
        {onClick && <ClickHandler onClick={onClick} />}
        {origin && (
          <CircleMarker center={[origin.lat, origin.lon]} radius={9} pathOptions={{ color: "#0a3350", fillColor: "#0a3350", fillOpacity: 0.9, weight: 3 }}>
            <Tooltip permanent direction="top" offset={[0, -8]}>{origin.label}</Tooltip>
          </CircleMarker>
        )}
        {points.map((p) => (
          <CircleMarker key={p.id} center={[p.lat, p.lon]} radius={p.radius ?? 8} pathOptions={{ color: "#fff", weight: 2, fillColor: p.color ?? "#20a39e", fillOpacity: 0.95 }}>
            <Tooltip direction="top" offset={[0, -6]}>{p.label}</Tooltip>
            {p.popup && <Popup>{p.popup}</Popup>}
          </CircleMarker>
        ))}
      </MapContainer>
    </div>
  );
}
