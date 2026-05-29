import { useEffect, useRef } from "react";
import { useMap } from "@vis.gl/react-google-maps";

const TRACK_COLORS = {
  live: "#1b365d",
  estimated: "#a78b71",
  anomaly: "#c6554c",
  default: "#5783a5",
};

export default function VesselTrack({ vessel, visible, highlighted = false }) {
  const map = useMap();
  const polylineRef = useRef(null);
  const dotRefs = useRef([]);

  useEffect(() => {
    if (!map || !visible) {
      if (polylineRef.current) {
        polylineRef.current.setMap(null);
        polylineRef.current = null;
      }
      dotRefs.current.forEach((d) => d.setMap(null));
      dotRefs.current = [];
      return;
    }

    const track = vessel?.full_track;
    if (!track || track.length < 2) {
      if (polylineRef.current) {
        polylineRef.current.setMap(null);
        polylineRef.current = null;
      }
      dotRefs.current.forEach((d) => d.setMap(null));
      dotRefs.current = [];
      return;
    }

    const path = track.map((p) => ({ lat: p.lat, lng: p.lng }));
    const color = vessel.anomalies?.length
      ? TRACK_COLORS.anomaly
      : vessel.location_mode === "live"
        ? TRACK_COLORS.live
        : vessel.location_mode === "estimated"
          ? TRACK_COLORS.estimated
          : TRACK_COLORS.default;

    const polylineOptions = {
      strokeColor: color,
      strokeOpacity: highlighted ? 0.88 : 0.38,
      strokeWeight: highlighted ? 3.2 : 1.9,
      zIndex: highlighted ? 30 : 10,
    };

    if (polylineRef.current) {
      polylineRef.current.setPath(path);
      polylineRef.current.setOptions(polylineOptions);
    } else {
      polylineRef.current = new google.maps.Polyline({
        path,
        geodesic: true,
        ...polylineOptions,
        map,
      });
    }

    dotRefs.current.forEach((d) => d.setMap(null));
    if (highlighted) {
      const step = Math.max(1, Math.floor(track.length / 30));
      const dotPoints = track.filter((_, i) => i % step === 0 || i === track.length - 1);
      dotRefs.current = dotPoints.map((p) =>
        new google.maps.Marker({
          position: { lat: p.lat, lng: p.lng },
          map,
          icon: {
            path: google.maps.SymbolPath.CIRCLE,
            scale: 2.5,
            fillColor: color,
            fillOpacity: 0.9,
            strokeColor: "#faf7f1",
            strokeWeight: 0.8,
          },
          clickable: false,
        }),
      );
    } else {
      dotRefs.current = [];
    }

    return () => {
      if (polylineRef.current) {
        polylineRef.current.setMap(null);
        polylineRef.current = null;
      }
      dotRefs.current.forEach((d) => d.setMap(null));
      dotRefs.current = [];
    };
  }, [map, vessel?.full_track, vessel?.location_mode, vessel?.anomalies, visible, highlighted]);

  return null;
}
