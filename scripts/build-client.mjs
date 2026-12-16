import {copyFileSync} from 'node:fs';
copyFileSync('src/client/index.html', 'app/web/competitive.html');
copyFileSync('src/client/style.css', 'app/web/client/style.css');
