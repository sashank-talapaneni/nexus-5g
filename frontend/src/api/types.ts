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
export type TelemetryFrame = S["TelemetryFrame"];
export type StateResponse = S["StateResponse"];
export type GroundTruth = S["GroundTruth"];
export type InjectRequest = S["InjectRequest"];
export type FaultType = S["FaultType"];
export type Topology = S["Topology"];
export type HelloMessage = S["HelloMessage"];
export type FramesMessage = S["FramesMessage"];
export type EventMessage = S["EventMessage"];
export type StreamMessage = HelloMessage | FramesMessage | EventMessage | { type: "pong" };
