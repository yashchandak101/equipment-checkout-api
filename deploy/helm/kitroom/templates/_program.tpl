{{/*
One program: its pods, how many there are, and an address if it has a port. All of them are made
the same way, so what's right for one is right for all.

  root      the chart itself ($)
  name      as in .Values.programs
  image     api, web or gateway
  command   a list, or nothing for the image's own
  settings  environment variables, as text
  port      if others talk to it
  metrics   the port for Prometheus, if it's another one
  ready     the path that says whether it can work
  alive     the path that says whether it still runs
  goodbye   seconds that it may take to finish what it's doing
  alone     true if there must never be two, not even for a moment
*/}}
{{- define "kitroom.program" -}}
{{- $size := index .root.Values.programs .name -}}
{{- $full := printf "%s-%s" .root.Release.Name .name -}}
{{- $labels := printf "%s\napp.kubernetes.io/component: %s" (include "kitroom.selector" .root) .name -}}
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {{ $full }}
  labels:
    {{- include "kitroom.labels" .root | nindent 4 }}
    app.kubernetes.io/component: {{ .name }}
spec:
  {{- if not $size.max }}
  replicas: {{ $size.min }}
  {{- end }}
  revisionHistoryLimit: 5
  strategy:
    {{- if .alone }}
    type: Recreate
    {{- else }}
    rollingUpdate:
      # A new one has to be ready before an old one goes.
      maxUnavailable: 0
      maxSurge: 1
    {{- end }}
  selector:
    matchLabels:
      {{- $labels | nindent 6 }}
  template:
    metadata:
      labels:
        {{- include "kitroom.labels" .root | nindent 8 }}
        app.kubernetes.io/component: {{ .name }}
    spec:
      serviceAccountName: {{ .root.Release.Name }}
      automountServiceAccountToken: false
      enableServiceLinks: false
      terminationGracePeriodSeconds: {{ .goodbye | default 45 }}
      securityContext:
        {{- include "kitroom.podSecurity" . | nindent 8 }}
      {{- with .root.Values.image.pullSecrets }}
      imagePullSecrets:
        {{- toYaml . | nindent 8 }}
      {{- end }}
      # On different servers, and in different buildings, if there are any.
      topologySpreadConstraints:
        {{- range list "kubernetes.io/hostname" "topology.kubernetes.io/zone" }}
        - maxSkew: 1
          topologyKey: {{ . }}
          whenUnsatisfiable: ScheduleAnyway
          labelSelector:
            matchLabels:
              {{- $labels | nindent 14 }}
        {{- end }}
      containers:
        - name: {{ .name }}
          image: {{ include "kitroom.image" . }}
          imagePullPolicy: {{ .root.Values.image.pullPolicy }}
          {{- with .command }}
          command: {{ toJson . }}
          {{- end }}
          env:
            {{- .settings | nindent 12 }}
          {{- if ne .image "web" }}
          envFrom:
            - secretRef:
                name: {{ .root.Values.secretName }}
          {{- end }}
          {{- if or .port .metrics }}
          ports:
            {{- with .port }}
            - name: http
              containerPort: {{ . }}
            {{- end }}
            {{- with .metrics }}
            - name: metrics
              containerPort: {{ . }}
            {{- end }}
          {{- end }}
          {{- if .port }}
          startupProbe:
            {{- include "kitroom.probe" (dict "path" .alive) | nindent 12 }}
            periodSeconds: 2
            failureThreshold: 60
          readinessProbe:
            {{- include "kitroom.probe" (dict "path" .ready) | nindent 12 }}
            periodSeconds: 5
            timeoutSeconds: 3
            failureThreshold: 2
          # Only about this program. If PostgreSQL is away, starting again helps nobody.
          livenessProbe:
            {{- include "kitroom.probe" (dict "path" .alive) | nindent 12 }}
            periodSeconds: 10
            timeoutSeconds: 5
            failureThreshold: 6
          lifecycle:
            preStop:
              # Kubernetes takes a pod off the list and stops it at the same moment. For a few
              # seconds, others still send requests, so it has to keep answering.
              sleep:
                seconds: 8
          {{- else if .metrics }}
          startupProbe:
            httpGet: { path: /metrics, port: metrics }
            periodSeconds: 3
            failureThreshold: 60
          livenessProbe:
            httpGet: { path: /metrics, port: metrics }
            periodSeconds: 30
            timeoutSeconds: 10
            failureThreshold: 4
          {{- end }}
          resources:
            requests:
              {{- toYaml $size.requests | nindent 14 }}
            limits:
              {{- toYaml $size.limits | nindent 14 }}
          securityContext:
            {{- include "kitroom.containerSecurity" . | nindent 12 }}
          volumeMounts:
            - name: scratch
              mountPath: /tmp
            {{- if eq .image "web" }}
            - name: cache
              mountPath: /app/.next/cache
            {{- end }}
      volumes:
        - name: scratch
          emptyDir: {}
        {{- if eq .image "web" }}
        - name: cache
          emptyDir: {}
        {{- end }}
{{- if .port }}
---
apiVersion: v1
kind: Service
metadata:
  name: {{ $full }}
  labels:
    {{- include "kitroom.labels" .root | nindent 4 }}
    app.kubernetes.io/component: {{ .name }}
  annotations:
    # The load balancer of AWS asks here before it sends anyone. Others ignore this.
    alb.ingress.kubernetes.io/healthcheck-path: {{ .ready }}
spec:
  selector:
    {{- $labels | nindent 4 }}
  ports:
    - name: http
      port: {{ .port }}
      targetPort: http
{{- end }}
{{- if $size.max }}
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: {{ $full }}
  labels:
    {{- include "kitroom.labels" .root | nindent 4 }}
    app.kubernetes.io/component: {{ .name }}
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: {{ $full }}
  minReplicas: {{ $size.min }}
  maxReplicas: {{ $size.max }}
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: {{ $size.cpu }}
  behavior:
    # Quickly more, and slowly less. The next wave often comes a minute after the last one.
    scaleUp:
      stabilizationWindowSeconds: 0
      policies:
        - { type: Percent, value: 100, periodSeconds: 30 }
        - { type: Pods, value: 2, periodSeconds: 30 }
      selectPolicy: Max
    scaleDown:
      stabilizationWindowSeconds: 300
{{- end }}
{{- if gt (int $size.min) 1 }}
---
# When a server is emptied for an update, the others have to stay.
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: {{ $full }}
  labels:
    {{- include "kitroom.labels" .root | nindent 4 }}
    app.kubernetes.io/component: {{ .name }}
spec:
  maxUnavailable: 1
  selector:
    matchLabels:
      {{- $labels | nindent 6 }}
{{- end }}
{{ end }}

{{/* Kubernetes asks by number, and Django only answers to names that it knows. */}}
{{- define "kitroom.probe" -}}
httpGet:
  path: {{ .path }}
  port: http
  httpHeaders:
    - { name: Host, value: localhost }
{{- end }}
