# syntax=docker/dockerfile:1
# The mt5 image: Wine, the MT5 terminal on a virtual display, Windows Python with MetaTrader5
# (docs/specs/backtester/B0-mt5-terminal D-1, D-2, D-4).
FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0

# Staging, not stable: stable stops MT5 build 6380 at "A debugger has been found" (D-1).
ARG WINE_VERSION=11.23~trixie-1
ARG PYTHON_VERSION=3.12.10
ARG MT5_PY_VERSION=5.0.6231
ARG NUMPY_VERSION=2.5.5

ENV DEBIAN_FRONTEND=noninteractive
RUN dpkg --add-architecture i386 \
 && apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && mkdir -p /etc/apt/keyrings \
 && curl -fsSL -o /etc/apt/keyrings/winehq-archive.key https://dl.winehq.org/wine-builds/winehq.key \
 && curl -fsSL -o /etc/apt/sources.list.d/winehq-trixie.sources \
      https://dl.winehq.org/wine-builds/debian/dists/trixie/winehq-trixie.sources \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
      "winehq-staging=$WINE_VERSION" "wine-staging=$WINE_VERSION" \
      "wine-staging-amd64=$WINE_VERSION" "wine-staging-i386:i386=$WINE_VERSION" \
      xvfb xauth x11vnc supervisor python3 \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --uid 10001 --create-home --shell /bin/sh mt5
USER mt5
WORKDIR /home/mt5
ENV HOME=/home/mt5 \
    WINEPREFIX=/home/mt5/.wine \
    WINEARCH=win64 \
    WINEDEBUG=-all \
    WINEDLLOVERRIDES="mscoree,mshtml,winealsa.drv,winepulse.drv="

RUN wineboot --init && wineserver -w

# Windows Python and MetaTrader5 stay in the image, outside the volume (D-6).
RUN curl -fsSL -o /tmp/python.exe \
      "https://www.python.org/ftp/python/$PYTHON_VERSION/python-$PYTHON_VERSION-amd64.exe" \
 && xvfb-run -a wine /tmp/python.exe /quiet InstallAllUsers=1 'TargetDir=C:\Python312' \
      Include_launcher=0 Include_test=0 Include_doc=0 Include_tcltk=0 Shortcuts=0 PrependPath=0 \
 && wineserver -w \
 && rm /tmp/python.exe \
 && wine 'C:\Python312\python.exe' -m pip install --no-cache-dir --disable-pip-version-check \
      "MetaTrader5==$MT5_PY_VERSION" "numpy==$NUMPY_VERSION" \
 && wineserver -w

# The generic installer runs only here and is not kept (D-2). It starts the terminal when done.
RUN curl -fsSL -o /tmp/mt5setup.exe \
      https://download.mql5.com/cdn/web/metaquotes.software.corp/mt5/mt5setup.exe \
 && xvfb-run -a sh -c ' \
      wine /tmp/mt5setup.exe /auto & \
      t="$WINEPREFIX/drive_c/Program Files/MetaTrader 5/terminal64.exe"; \
      for i in $(seq 600); do [ -f "$t" ] && break; sleep 1; done; \
      wait; sleep 15; wineserver -k; wineserver -w' \
 && rm -rf /tmp/mt5setup.exe "$WINEPREFIX/drive_c/users/mt5/AppData/Roaming/MetaQuotes" \
 && test -f "$WINEPREFIX/drive_c/Program Files/MetaTrader 5/terminal64.exe"

COPY mt5ctl.py probe.py bridge.py mt5-check supervisord.conf /opt/mt5/
ENV PATH="/opt/mt5:$PATH" DISPLAY=:99 WINEPATH="C:\\Python312"
EXPOSE 5900 8100
CMD ["supervisord", "-c", "/opt/mt5/supervisord.conf"]
