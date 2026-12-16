FROM gcr.io/oss-fuzz-base/base-builder-python@sha256:63ec2069b22b836288c00fca89029c41e14d08590f022fe3386d091c25d79c98
COPY . $SRC/kiosk-app-ms
WORKDIR $SRC/kiosk-app-ms
COPY .clusterfuzzlite/build.sh $SRC/
