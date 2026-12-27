#!/bin/bash

echo "Nice"
echo "You are Cool"
echo "because you not only use,you host presenter"

echo "we install now the requirements"

sudo apt update

sudo apt install python3 -y
sudo apt install ca-certificates -y
sudo apt install openssl -y
sudo apt install certbot -y
sudo apt install wget -y
sudo apt install python3-matrix-nio -y

echo "that was all requirements"
echo "now we make folders"

sudo mkdir -p /.presenter
cd /.presenter
sudo mkdir -p ./legal
sudo mkdir -p ./web
sudo mkdir -p ./projects

echo "now we download files with wget"
sudo wget -O configurate.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/configurate.py
sudo wget -O feed.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/feed.py
sudo wget -O GitHub.png https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/GitHub.png
sudo wget -O icon.png https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/icon.png
sudo wget -O matrix.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/matrix.py
sudo wget -O matrix_setup.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/matrix_setup.py
sudo wget -O odp.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/odp.py
sudo wget -O praesi.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/praesi.py
sudo wget -O updater.py https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/updater.py
sudo wget -O UPDATES.md https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/UPDATES.md
sudo wget -O version.txt https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/version.txt
sudo wget -O wake.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/wake.html
sudo wget wake.json https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/wake.json
sudo wget tls.json https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/tls.json

sudo rm -rf ./wake.json.*
sudo rm -rf ./tls.json.*

echo "we downloade more files"

cd ./web
sudo wget -O editor.css https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/editor.css
sudo wget -O editor.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/editor.html
sudo wget -O editor.js https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/editor.js
sudo wget -O feed.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/feed.html
sudo wget -O index.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/index.html
sudo wget -O player.css https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/player.css
sudo wget -O player.js https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/player.js
sudo wget -O print.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/print.html
sudo wget -O remote.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/remote.html
sudo wget -O seiten.css https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/seiten.css
sudo wget -O shared.js https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/shared.js
sudo wget -O side.js https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/side.js
sudo wget -O start.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/start.html

echo "this is line 60"
echo "we download now 4 Files before we finish"

cd ..
cd ./legal

sudo wget -O datenschutz.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/datenschutz.html
sudo wget -O impressum.html https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/impressum.html
sudo wget -O nutzungsbedingungen https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/nutzungsbedingungen

sudo wget -O /etc/systemd/system/presenter.service https://raw.githubusercontent.com/Change-Goose/presenter/refs/heads/main/presenter.service

sudo systemctl daemon-reload
sudo systemctl unmask presenter.service
systemctl enable presenter.service
sudo systemctl restart presenter.service

cd ..

python3 configurate.py

python3 matrix_setup.py

sudo systemctl daemon-reload
sudo systemctl unmask presenter.service
systemctl enable presenter.service
sudo systemctl restart presenter.service

echo "Presenter is Running on Port 9443"
echo "You need to edit the 3 files in /.presenter/legal with nano as Root because that is about an act from the European Union"
echo "The Whole Project is on German and NOW no english translation exist!"
echo "i do not know why i make the textes in this skript on English"
echo "this is Line 90"

echo "to update presenter you must instll it again"
echo "no Datas are going lost"
echo "The instalation of Presenter is now finished!"
echo "Reade please the whole text that are comming after you configurated presenter"

echo "if you changed the 3 files in /.presenter/legal execute the command"
echo "sudo systemctl restart presenter.services"

echo "this is line 105"
