FROM gcr.io/oss-fuzz-base/base-builder-python@sha256:a7d264f69c3de7d5d82503d99e3007502c01fac2151c8e2b207d52375dd30136
COPY . $SRC/kiosk-app-ms
WORKDIR $SRC/kiosk-app-ms
COPY .clusterfuzzlite/build.sh $SRC/
