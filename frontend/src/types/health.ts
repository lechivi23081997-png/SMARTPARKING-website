export interface SqliteDependencyHealth {
  path: string;
  status: string;
  journal_mode?: string;
  foreign_keys?: number;
  detail?: string;
}

export interface MqttDependencyHealth {
  status: string;
  host: string;
  port: number;
  detail?: string;
}

export interface SystemHealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  dependencies: {
    sqlite: SqliteDependencyHealth;
    mqtt: MqttDependencyHealth;
  };
}
