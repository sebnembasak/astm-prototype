import { formatUtcTime, PC_ACTION, PC_WATCH } from './format.js';

const PADDING = { top: 6, right: 6, bottom: 22, left: 40 };
const HIGHEST = -2.5;  // Powers of ten at the ends of the probability axis
const LOWEST = -10;
const TICK_MINUTES = [15, 30, 60];
const TICK_SPACING_PX = 80;
const PICK_RADIUS_PX = 14;
const COLORS = { grid: '#ffffff1c', text: '#a3a6a8', action: '#e2503f', watched: '#b9bcbd', low: '#6d7274', selected: '#fff' };

function scales(canvas, { start, end }) {
    const duration = end - start;
    const width = canvas.clientWidth - PADDING.left - PADDING.right;
    const height = canvas.clientHeight - PADDING.top - PADDING.bottom;
    return {
        x: time => PADDING.left + width * (time - start) / duration,
        time: x => start + duration * (x - PADDING.left) / width,
        y: probability => {
            const power = Math.max(Math.log10(probability || 1e-30), LOWEST);
            return PADDING.top + height * (HIGHEST - power) / (HIGHEST - LOWEST);
        },
    };
}

function superscript(power) {
    return `10${[...String(power)].map(ch => ch === '-' ? '⁻' : '⁰¹²³⁴⁵⁶⁷⁸⁹'[ch]).join('')}`;
}

/** Draws every event at its closest approach; collision probability rises on a log scale. */
export function drawTimeline(canvas, { events, start, end, selected }) {
    const { clientWidth: width, clientHeight: height } = canvas;
    if (!width) return;
    canvas.width = width * devicePixelRatio;
    canvas.height = height * devicePixelRatio;
    const { x, y } = scales(canvas, { start, end });
    const context = canvas.getContext('2d');
    context.scale(devicePixelRatio, devicePixelRatio);
    context.font = '13px Archivo, sans-serif';
    context.textBaseline = 'middle';

    const line = (probability, color, dash = []) => {
        const at = Math.round(y(probability)) + 0.5;
        context.strokeStyle = color;
        context.setLineDash(dash);
        context.beginPath();
        context.moveTo(PADDING.left, at);
        context.lineTo(width - PADDING.right, at);
        context.stroke();
        context.fillStyle = COLORS.text;
        context.textAlign = 'right';
        context.fillText(superscript(Math.round(Math.log10(probability))), PADDING.left - 8, at);
    };
    line(PC_WATCH, COLORS.grid);
    line(PC_ACTION, COLORS.action, [4, 3]);
    context.setLineDash([]);

    context.textAlign = 'center';
    context.fillStyle = COLORS.text;
    const steps = TICK_MINUTES.map(minutes => minutes * 60000);
    const step = steps.find(size => x(start + size) - x(start) >= TICK_SPACING_PX) ?? steps.at(-1);
    for (let time = start; time <= end; time += step) {
        const at = Math.min(Math.max(x(time), PADDING.left + 8), width - 20);
        context.fillText(formatUtcTime(time).slice(0, 5), at, height - 9);
    }

    const dot = ({ time, collision_probability: probability }, color, radius) => {
        context.fillStyle = color;
        context.beginPath();
        context.arc(x(time), y(probability), radius, 0, 2 * Math.PI);
        context.fill();
    };
    for (const event of [...events].reverse()) {
        const probability = event.collision_probability;
        if (probability >= PC_ACTION) dot(event, COLORS.action, 3);
        else dot(event, probability >= PC_WATCH ? COLORS.watched : COLORS.low, 1.7);
    }
    if (selected) {
        context.strokeStyle = COLORS.selected;
        context.lineWidth = 1.5;
        context.beginPath();
        context.arc(x(selected.time), y(selected.collision_probability), 7, 0, 2 * Math.PI);
        context.stroke();
    }
}

/** Time under the pointer, and the event there if one is close enough. */
export function timeAt(canvas, { offsetX, offsetY }, { events, start, end }) {
    const { x, y, time } = scales(canvas, { start, end });
    let nearest = null;
    let smallest = PICK_RADIUS_PX;
    for (const event of events) {
        const distance = Math.hypot(x(event.time) - offsetX, y(event.collision_probability) - offsetY);
        if (distance < smallest) [nearest, smallest] = [event, distance];
    }
    return { time: time(offsetX), nearest };
}
