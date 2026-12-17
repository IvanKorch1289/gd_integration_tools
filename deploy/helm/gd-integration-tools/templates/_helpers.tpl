{{/*
Адрес образа: repository:tag.

Тег обязателен. В registry нет образа «по умолчанию»: CI (image.yml) после
скана и подписи выдаёт теги sha-<commit>, <ветка> и latest. Пустой тег должен
падать на рендере, а не ImagePullBackOff в кластере.
*/}}
{{- define "gd-integration-tools.image" -}}
{{- printf "%s:%s" .Values.image.repository (required "image.tag обязателен: укажите --set image.tag=<тег опубликованного образа>" .Values.image.tag) -}}
{{- end -}}
