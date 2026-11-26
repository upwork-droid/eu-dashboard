# The EU TPD dashboard on Cloud Run: nginx serves site/ (the dashboard, its data and the member cards) behind an Auth0 login.
# The login service (login/app: KAI's login code, copied unchanged and set up by environment variables) runs next to nginx on
# 127.0.0.1:8001. MAIA (the chat): nginx forwards /api/ to maia-be (its own Cloud Run service) when MAIA_BE_URL is set; without it
# /api/ answers 404 and the page's chat panel stays hidden (it shows only when /api/health answers).
# Built by Cloud Build from this folder (deploy_cloudrun.sh); .gcloudignore lists exactly what is sent.
FROM docker.io/library/nginx:1.27
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv curl \
 && rm -rf /var/lib/apt/lists/* \
 && python3 -m venv /opt/login/venv
COPY login/requirements.txt /opt/login/requirements.txt
RUN /opt/login/venv/bin/pip install --no-cache-dir -r /opt/login/requirements.txt
ENV PORT=8080
COPY nginx/site.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/05-login.sh /docker-entrypoint.d/05-login.sh
COPY nginx/10-login.sh /docker-entrypoint.d/10-login.sh
COPY nginx/maia/ /etc/nginx/templates/maia/
COPY nginx/maia/06-maia.envsh /docker-entrypoint.d/06-maia.envsh
COPY login/app /opt/login/app
COPY site/ /usr/share/nginx/html/
RUN rm -f /etc/nginx/templates/maia/06-maia.envsh \
 && chmod -R a+rX /usr/share/nginx/html /etc/nginx/templates /opt/login \
 && chmod 755 /docker-entrypoint.d/05-login.sh /docker-entrypoint.d/06-maia.envsh /docker-entrypoint.d/10-login.sh
EXPOSE 8080
