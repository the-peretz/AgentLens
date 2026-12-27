{{- define "agentlens.labels" -}}
app.kubernetes.io/name: agentlens
app.kubernetes.io/instance: {{ .Release.Name | quote }}
{{- end -}}
{{- define "agentlens.runtime" -}}
image: {{ required "Set image to a published AgentLens image" .Values.image | quote }}
securityContext:
  allowPrivilegeEscalation: false
  runAsNonRoot: true
  runAsUser: 10001
  capabilities:
    drop: ["ALL"]
envFrom:
  - secretRef:
      name: {{ .Values.appSecret | quote }}
env:
  - name: AUTH_PROVIDER
    value: {{ .Values.authProvider | quote }}
  - name: GITHUB_ORG
    value: {{ .Values.githubOrg | quote }}
  - name: AGENTLENS_DEMO
    value: "false"
  - name: DATABASE_PASSWORD_FILE
    value: ""
{{- end -}}
