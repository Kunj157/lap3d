import { X } from 'lucide-react'
import { type RefObject } from 'react'

export function About({ dialog }: { dialog: RefObject<HTMLDialogElement | null> }) {
  return (
    <dialog ref={dialog} className="about" aria-labelledby="about-title" onClick={(e) => e.target === e.currentTarget && e.currentTarget.close()}>
      <div className="about-body">
        <button className="icon-button about-close" onClick={() => dialog.current?.close()} aria-label="Close">
          <X size={18} strokeWidth={1.5} />
        </button>
        <h2 id="about-title">How a flight becomes a race</h2>
        <p>
          A pilot flew a small race drone through 7 gates in a hall. Motion capture cameras measured the place and the tilt of the drone 120 times
          per second. This page cuts six of these flights into 43 laps and lets each one race against the best lap.
        </p>
        <h3>What you see</h3>
        <ul>
          <li>The yellow drone flies the lap that you picked. The pale drone flies the best lap, the calculated lap, or the line from the camera if the lap has one. Both start at gate 1 at the same moment. The pale drone waits there when its lap ends.</li>
          <li>The ribbon is the way of the lap. It tilts with the drone, and its colour is the speed.</li>
          <li>The curve below the numbers is the time lost against the pale drone. Where it rises, the lap loses time.</li>
        </ul>
        <h3>The sticks and the load</h3>
        <p>
          The two small boxes show the sticks of the radio, as the pilot moves them. The pale dot is the best lap at the same moment. The load is what
          the drone feels: 1 g is hovering. A stick travel is the way from one end to the other end, for roll, pitch and yaw together.
        </p>
        <h3>Where the reasons come from</h3>
        <p>
          A longer way costs time that the page can calculate. The rest is a slower pace. A model of all 43 laps shares it between the speed at the
          gate, the lowest speed in the turn and the throttle. On a flight that the model never saw, it misses the lost time of a part by 19 ms
          (median). It describes the laps of one pilot and proves nothing about other pilots.
        </p>
        <h3>The calculated lap</h3>
        <p>
          Nobody flew this lap. A model looks for the fastest line through all gates with a thrust of at most 4.1 g. That is the effort of the best
          lap (the root mean square of its thrust). The model may turn as fast as the drone did, and it stays 30 cm away from the gate frames. On the real lines of 37 laps, the model needs the real time with a
          median error of 0.5 %, and at most 3.8 %. It is an estimate: the model knows the track by heart, flies without mistakes and does not need to
          see the next gate.
        </p>
        <h3>The line from the camera</h3>
        <p>
          The laps of flight 16p have a second line. It comes only from the camera on the drone and its motion sensor. A small model finds the corners
          of the gates in each picture. Their known places in the hall then tell where the drone is. The model never saw the pictures of this flight
          before. The line is 4.7 cm away from the measured one (median), and 12 cm at most. With the camera line, the curve below the numbers is the distance to the measured line, and the report uses only the camera and the
          recorder.
        </p>
        <h3>How the numbers work</h3>
        <p>
          A gate counts when the drone passes its opening. The time of that moment comes from the two measurements before and after it. Between two
          gates, the page finds the nearest place on the way of the best lap and compares the times there.
        </p>
        <h3>What is not real</h3>
        <p>
          The size and the place of the gates are measured. The colours, the stands, the floor and the lights of the hall are made for this page. The
          drone has its true size, but it is drawn larger when the camera is far away. Its shape is simplified.
        </p>
        <h3>Sources</h3>
        <p>
          Flights 13p to 18p of <a href="https://github.com/tii-racing/drone-racing-dataset">Race Against the Machine</a> by TII Racing, flown by MCK,{' '}
          <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. The data is changed: resampled and cut into laps. Papers:{' '}
          <a href="https://doi.org/10.1109/LRA.2024.3371288">the dataset</a> and{' '}
          <a href="https://doi.org/10.1109/LRA.2026.3653405">the later flights</a>.
        </p>
        <p>
          The code is open source under the MIT licence: <a href="https://github.com/Kunj157/lap3d">github.com/Kunj157/lap3d</a>.
        </p>
      </div>
    </dialog>
  )
}
