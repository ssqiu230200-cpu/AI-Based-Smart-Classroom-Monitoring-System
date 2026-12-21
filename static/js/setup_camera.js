// Camera Setup Assistant (camera upgrade 2): asks the server to read the camera for ~3 s and shows the NUMBERS
// it sends back (faces, sizes, lighting, blur, FPS) with plain advice. No picture ever comes to this page.

(function () {
  const button = document.getElementById("check-camera");
  const message = document.getElementById("setup-message");
  const show = (id, text) => { document.getElementById(id).textContent = text; };
  // Every text key written out in full (the language check looks for each key in the code)
  const LIGHT = { good: "setup.light_good", too_dark: "setup.light_too_dark", too_bright: "setup.light_too_bright",
                  backlight: "setup.light_backlight", unknown: "setup.light_unknown" };
  const ADVICE = { no_faces: "setup.advice_no_faces", move_closer: "setup.advice_move_closer",
                   higher_resolution: "setup.advice_higher_resolution", too_dark: "setup.advice_too_dark",
                   too_bright: "setup.advice_too_bright", backlight: "setup.advice_backlight",
                   blurry: "setup.advice_blurry", raise_camera: "setup.advice_raise_camera",
                   lower_camera: "setup.advice_lower_camera", slow: "setup.advice_slow",
                   all_good: "setup.advice_all_good" };
  const REASON = { demo: "setup.reason_demo", lesson_running: "setup.reason_lesson_running",
                   no_camera: "setup.reason_no_camera" };

  function say(key) {
    message.textContent = T(key);
    message.hidden = false;
  }

  function render(r) {
    show("setup-faces", r.faces);
    show("setup-resolution", T("setup.resolution_frames", { res: r.resolution, n: r.frames }));
    show("setup-sizes", T("setup.sizes_value", { near: r.near, far: r.far, small: r.too_small }));
    show("setup-lighting", T(LIGHT[r.lighting] || LIGHT.unknown));
    show("setup-lighting-sub", r.face_brightness === null
      ? T("setup.picture_brightness", { value: r.picture_brightness })
      : T("setup.face_background_brightness", { face: r.face_brightness, background: r.background_brightness }));
    show("setup-blur", r.blurry_pct === null ? "–" : T("setup.blurry_pct", { pct: r.blurry_pct }));
    show("setup-fps", r.fps);
    const list = document.getElementById("setup-advice");
    list.replaceChildren(...r.advice.map((key) => {
      const item = document.createElement("li");
      item.textContent = T(ADVICE[key] || ADVICE.all_good);
      return item;
    }));
    document.getElementById("setup-results").hidden = false;
    document.getElementById("setup-advice-card").hidden = false;
  }

  button.addEventListener("click", async () => {
    button.disabled = true;
    say("setup.checking");
    try {
      const response = await fetch("/api/camera/setup-check", {
        method: "POST", headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" }, body: "{}",
      });
      const answer = await response.json();
      if (!response.ok || !answer.ok) {
        say(REASON[answer.reason] || REASON.no_camera);
      } else {
        message.hidden = true;
        render(answer);
      }
    } catch (error) {
      say("setup.reason_no_camera");
    } finally {
      button.disabled = false;
    }
  });
})();
