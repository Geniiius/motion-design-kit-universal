import { Config } from "@remotion/cli/config";

// Salida compatible con todas las redes sociales (H.264 + yuv420p)
Config.setVideoImageFormat("jpeg");
Config.setCodec("h264");
Config.setPixelFormat("yuv420p");
Config.setCrf(18);
Config.setOverwriteOutput(true);
// WebGL por GPU (ANGLE): necesario para las escenas 3D con @remotion/three
Config.setChromiumOpenGlRenderer("angle");
// Chrome no dibuja lo que queda fuera del cuadro y, al saltar de un fotograma a otro, a veces olvida dibujarlo cuando entra:
// un objeto entero faltaba en un solo fotograma del vídeo. Así dibuja siempre toda la escena y ningún fotograma depende del anterior.
Config.setChromiumBlinkFeatures({ InfiniteCullRect: true });
