{{- define "kitroom.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/version: {{ include "kitroom.tag" . | quote }}
{{ include "kitroom.selector" . }}
{{- end }}

{{- define "kitroom.selector" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- define "kitroom.tag" -}}
{{ .Values.image.tag | default .Chart.AppVersion }}
{{- end }}

{{- define "kitroom.image" -}}
{{ .root.Values.image.registry }}/{{ .image }}:{{ include "kitroom.tag" .root }}
{{- end }}

{{/* Nobody is root, nobody can become root, and nobody can change the program. */}}
{{- define "kitroom.podSecurity" -}}
runAsNonRoot: true
runAsUser: 1000
runAsGroup: 1000
fsGroup: 1000
seccompProfile:
  type: RuntimeDefault
{{- end }}

{{- define "kitroom.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop: [ALL]
{{- end }}

{{/*
What the API, the workers and the others need. It's written into every pod and not into a
ConfigMap, so a changed setting starts new pods by itself. And if a new version needs a new
setting, the old pods never see it.
*/}}
{{- define "kitroom.backendSettings" -}}
- name: POD_IP
  valueFrom:
    fieldRef:
      fieldPath: status.podIP
# The web app asks by name, and Prometheus by number.
- name: DJANGO_ALLOWED_HOSTS
  value: api.{{ .Values.domain }},live.{{ .Values.domain }},{{ .Release.Name }}-api,$(POD_IP)
- name: WEB_URL
  value: https://{{ .Values.domain }}
- name: PUBLIC_API_URL
  value: https://api.{{ .Values.domain }}
- name: GATEWAY_URL
  value: https://trackers.{{ .Values.domain }}
- name: TRUSTED_PROXIES
  value: {{ .Values.proxiesInFront | quote }}
{{- range $name, $value := .Values.settings }}
- name: {{ $name }}
  value: {{ $value | quote }}
{{- end }}
{{- end }}
