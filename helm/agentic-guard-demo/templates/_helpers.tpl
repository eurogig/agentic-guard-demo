{{- define "agentic-guard-demo.fullname" -}}
{{ .Release.Name }}-agentic-guard-demo
{{- end -}}

{{- define "agentic-guard-demo.labels" -}}
app.kubernetes.io/name: agentic-guard-demo
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "agentic-guard-demo.secretName" -}}
{{- if .Values.secrets.existingSecret -}}
{{ .Values.secrets.existingSecret }}
{{- else -}}
{{ include "agentic-guard-demo.fullname" . }}-secrets
{{- end -}}
{{- end -}}

{{- define "agentic-guard-demo.corsOrigins" -}}
{{- if .Values.corsOrigins -}}
{{ .Values.corsOrigins }}
{{- else if .Values.ingress.enabled -}}
{{- if .Values.ingress.tls.enabled -}}
https://{{ .Values.ingress.host }}
{{- else -}}
http://{{ .Values.ingress.host }}
{{- end -}}
{{- end -}}
{{- end -}}
