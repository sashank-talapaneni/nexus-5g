import type { components } from "./generated";

/** Short aliases for the generated API schemas (T3). Never hand-write a shape that exists here. */
export type S = components["schemas"];
export type Incident = S["Incident"];
export type Alert = S["Alert"];
export type Diagnosis = S["Diagnosis"];
export type SafetyResult = S["SafetyResult"];
export type ActionSimulation = S["ActionSimulation"];
export type Prediction = S["Prediction"];
export type GraphContext = S["GraphContext"];
export type Forecast = S["Forecast"];
export type SourceStatus = S["SourceStatus"];
export type TelemetryMetrics = S["TelemetryMetrics"];
export type Mechanism = S["Mechanism"];
export type MetricQuality = S["MetricQuality"];
export type DataSource = S["DataSource"];
