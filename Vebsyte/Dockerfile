FROM nginx:alpine

# Копируем сайт
COPY index.html /usr/share/nginx/html/index.html

# Копируем конфиг Nginx
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80