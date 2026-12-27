#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdbool.h>
#include <stdint.h>
#ifdef __APPLE__
#include <dispatch/dispatch.h>
#elif defined(_WIN32)
#include <windows.h>
#else
#include <pthread.h>
#endif

extern bool pyxiom_call(int64_t, int64_t, int64_t *);

static PyObject *call_fallback(PyObject *self, PyObject *const *args) {
    PyObject *fallback = PyObject_GetAttrString(self, "fallback");
    if (!fallback) return NULL;
    if (fallback == Py_None) {
        Py_DECREF(fallback);
        PyErr_SetString(PyExc_ValueError, "Outside native domain, configure fallback");
        return NULL;
    }
    if (Py_EnterRecursiveCall(" calling pyxiom fallback")) {
        Py_DECREF(fallback);
        return NULL;
    }
    PyObject *result = PyObject_Vectorcall(fallback, args, 2, NULL);
    Py_LeaveRecursiveCall();
    Py_DECREF(fallback);
    return result;
}

static PyObject *pair(const int64_t *out) {
    PyObject *x = PyLong_FromLongLong(out[0]);
    if (!x) return NULL;
    PyObject *y = PyLong_FromLongLong(out[1]);
    PyObject *result = y ? PyTuple_Pack(2, x, y) : NULL;
    Py_DECREF(x);
    Py_XDECREF(y);
    return result;
}

static PyObject *payment(PyObject *self, PyObject *const *args, Py_ssize_t n) {
    if (n != 2 || !PyLong_CheckExact(args[0]) || !PyLong_CheckExact(args[1])) {
        PyErr_SetString(PyExc_TypeError, "Expected two exact integers");
        return NULL;
    }
    int overflow_a = 0, overflow_r = 0;
    long long a = PyLong_AsLongLongAndOverflow(args[0], &overflow_a);
    long long r = PyLong_AsLongLongAndOverflow(args[1], &overflow_r);
    if (PyErr_Occurred()) return NULL;
    int64_t out[2];
    if (overflow_a || overflow_r || !pyxiom_call(a, r, out)) {
        return call_fallback(self, args);
    }
    return pair(out);
}

/* Same layout as native_batch.rs. Only copied integers reach worker threads. */
typedef struct { int64_t values[2], state; } Row;
extern void pyxiom_batch(Row *, size_t);
#define MAX_WORKERS 32
typedef struct { Row *rows; size_t n; } Chunk;

#ifdef __APPLE__
static void compute_chunk(void *context, size_t index) {
    Chunk *chunk = (Chunk *)context + index;
    pyxiom_batch(chunk->rows, chunk->n);
}
#elif defined(_WIN32)
static DWORD WINAPI compute_chunk(void *context) {
    Chunk *chunk = context;
    pyxiom_batch(chunk->rows, chunk->n);
    return 0;
}
#else
static void *compute_chunk(void *context) {
    Chunk *chunk = context;
    pyxiom_batch(chunk->rows, chunk->n);
    return NULL;
}
#endif

static void compute_rows(Row *rows, size_t n, size_t count) {
    if (count > n) count = n;
    if (count == 1) {
        pyxiom_batch(rows, n);
        return;
    }
    Chunk chunks[MAX_WORKERS];
    size_t offset = 0;
    for (size_t i = 0; i < count; ++i) {
        size_t size = n / count + (i < n % count);
        chunks[i] = (Chunk){rows + offset, size};
        offset += size;
    }
#ifdef __APPLE__
    dispatch_apply_f(count, dispatch_get_global_queue(DISPATCH_QUEUE_PRIORITY_DEFAULT, 0),
                     chunks, compute_chunk);
#elif defined(_WIN32)
    HANDLE threads[MAX_WORKERS];
    size_t started = 0;
    while (started + 1 < count) {
        HANDLE worker = CreateThread(NULL, 0, compute_chunk, &chunks[started], 0, NULL);
        if (!worker) break;
        threads[started++] = worker;
    }
    for (size_t i = started; i < count; ++i) compute_chunk(&chunks[i]);
    for (size_t i = 0; i < started; ++i) {
        WaitForSingleObject(threads[i], INFINITE);
        CloseHandle(threads[i]);
    }
#else
    pthread_t threads[MAX_WORKERS];
    size_t started = 0;
    while (started + 1 < count &&
           pthread_create(&threads[started], NULL, compute_chunk, &chunks[started]) == 0)
        ++started;
    for (size_t i = started; i < count; ++i) compute_chunk(&chunks[i]);
    for (size_t i = 0; i < started; ++i) pthread_join(threads[i], NULL);
#endif
}

static int read_rows(PyObject *items, Row *rows, PyObject **large) {
    for (Py_ssize_t i = 0; i < PyTuple_GET_SIZE(items); ++i) {
        PyObject *item = PyTuple_GET_ITEM(items, i);
        if (!(PyTuple_CheckExact(item) || PyList_CheckExact(item)) ||
            PySequence_Fast_GET_SIZE(item) != 2) {
            PyErr_Format(PyExc_TypeError, "Expected a pair at index %zd", i);
            return -1;
        }
        PyObject *a = PySequence_Fast_GET_ITEM(item, 0);
        PyObject *r = PySequence_Fast_GET_ITEM(item, 1);
        if (!PyLong_CheckExact(a) || !PyLong_CheckExact(r)) {
            PyErr_Format(PyExc_TypeError, "Expected two exact integers at index %zd", i);
            return -1;
        }
        int oa = 0, orate = 0;
        rows[i].values[0] = PyLong_AsLongLongAndOverflow(a, &oa);
        rows[i].values[1] = PyLong_AsLongLongAndOverflow(r, &orate);
        if (PyErr_Occurred()) return -1;
        rows[i].state = 0;
        if (oa || orate) {
            rows[i].state = -1;
            // Keep borrowed values from mutable lists alive across allocation.
            Py_INCREF(a);
            Py_INCREF(r);
            PyObject *saved = PyTuple_Pack(2, a, r);
            Py_DECREF(a);
            Py_DECREF(r);
            if (!saved) return -1;
            int rc = PyList_Append(large, saved);
            Py_DECREF(saved);
            if (rc < 0) return -1;
        }
    }
    return 0;
}

/* Fast path for native totals. Overflow or fallback requests a second pass
   with Python integers, preserving arbitrary precision and exception order. */
static bool add_overflows(int64_t *sum, int64_t value) {
#ifdef _MSC_VER
    if ((value > 0 && *sum > INT64_MAX - value) ||
        (value < 0 && *sum < INT64_MIN - value)) return true;
    *sum += value;
    return false;
#else
    return __builtin_add_overflow(*sum, value, sum);
#endif
}

static bool sum_rows(const Row *rows, Py_ssize_t n, int64_t *sums) {
    for (Py_ssize_t i = 0; i < n; ++i) {
        if (rows[i].state != 1 ||
            add_overflows(&sums[0], rows[i].values[0]) ||
            add_overflows(&sums[1], rows[i].values[1]))
            return false;
    }
    return true;
}

static PyObject *materialize(PyObject *self, Row *rows, Py_ssize_t n,
                             PyObject *large, int totals) {
    PyObject *result = totals ? NULL : PyList_New(n);
    if (!totals && !result) return NULL;
    PyObject *sums[2] = {NULL, NULL};
    if (totals) {
        sums[0] = PyLong_FromLong(0);
        sums[1] = PyLong_FromLong(0);
        if (!sums[0] || !sums[1]) goto error;
    }
    Py_ssize_t next = 0;
    for (Py_ssize_t i = 0; i < n; ++i) {
        PyObject *value;
        if (rows[i].state == 1) {
            value = pair(rows[i].values);
        } else {
            PyObject *input = rows[i].state == -1
                ? Py_NewRef(PyList_GET_ITEM(large, next)) : pair(rows[i].values);
            if (rows[i].state == -1) ++next;
            if (!input) goto error;
            PyObject *args[] = {PyTuple_GET_ITEM(input, 0), PyTuple_GET_ITEM(input, 1)};
            value = call_fallback(self, args);
            Py_DECREF(input);
        }
        if (!value) goto error;
        if (!PyTuple_CheckExact(value) || PyTuple_GET_SIZE(value) != 2 ||
            !PyLong_CheckExact(PyTuple_GET_ITEM(value, 0)) ||
            !PyLong_CheckExact(PyTuple_GET_ITEM(value, 1))) {
            Py_DECREF(value);
            PyErr_Format(PyExc_TypeError, "Invalid fallback result at index %zd", i);
            goto error;
        }
        if (!totals) {
            PyList_SET_ITEM(result, i, value);
        } else {
            for (int k = 0; k < 2; ++k) {
                PyObject *sum = PyNumber_Add(sums[k], PyTuple_GET_ITEM(value, k));
                if (!sum) { Py_DECREF(value); goto error; }
                Py_SETREF(sums[k], sum);
            }
            Py_DECREF(value);
        }
    }
    if (!totals) return result;
    result = PyTuple_Pack(2, sums[0], sums[1]);
    Py_DECREF(sums[0]);
    Py_DECREF(sums[1]);
    return result;
error:
    Py_XDECREF(result);
    Py_XDECREF(sums[0]);
    Py_XDECREF(sums[1]);
    return NULL;
}

static PyObject *run_batch(PyObject *self, PyObject *payments, long workers,
                           int totals, int guarded);

static PyObject *payment_batch(PyObject *self, PyObject *args, PyObject *kwargs) {
    static char *keywords[] = {"payments", "workers", "totals", NULL};
    PyObject *payments, *worker_arg = NULL, *total_arg = Py_False;
    if (!PyArg_ParseTupleAndKeywords(args, kwargs, "O|$OO:split_payment_batch",
          keywords, &payments, &worker_arg, &total_arg)) return NULL;
    if ((worker_arg && !PyLong_CheckExact(worker_arg)) || !PyBool_Check(total_arg)) {
        PyErr_SetString(PyExc_TypeError, "Expected integer workers and boolean totals");
        return NULL;
    }
    long workers = worker_arg ? PyLong_AsLong(worker_arg) : 1;
    if (PyErr_Occurred()) return NULL;
    if (workers < 1 || workers > MAX_WORKERS) {
        PyErr_SetString(PyExc_ValueError, "workers must be in 1..32");
        return NULL;
    }
    return run_batch(self, payments, workers, total_arg == Py_True, 0);
}

/* A speculative rewrite must never consume a generator or call a configurable
   fallback. None asks the generated wrapper to run the original loop. */
static PyObject *try_totals(PyObject *self, PyObject *payments) {
    if (!PyList_CheckExact(payments) && !PyTuple_CheckExact(payments)) Py_RETURN_NONE;
    return run_batch(self, payments, 1, 1, 1);
}

static PyObject *run_batch(PyObject *self, PyObject *payments, long workers,
                           int totals, int guarded) {
    PyObject *items = PySequence_Tuple(payments);
    if (!items) return NULL;
    Py_ssize_t n = PyTuple_GET_SIZE(items);
    if (!n) {
        Py_DECREF(items);
        return totals ? Py_BuildValue("(ii)", 0, 0) : PyList_New(0);
    }
    if ((size_t)n > PY_SSIZE_T_MAX / sizeof(Row)) {
        Py_DECREF(items);
        return PyErr_NoMemory();
    }
    Row *rows = PyMem_Calloc((size_t)n, sizeof(Row));
    if (!rows) { Py_DECREF(items); return PyErr_NoMemory(); }
    PyObject *large = PyList_New(0);
    PyObject *result = NULL;
    if (large && read_rows(items, rows, large) == 0) {
        int64_t sums[2] = {0, 0};
        bool summed;
        Py_BEGIN_ALLOW_THREADS
        compute_rows(rows, (size_t)n, (size_t)workers);
        summed = totals && sum_rows(rows, n, sums);
        Py_END_ALLOW_THREADS
        if (PyErr_CheckSignals() == 0)
            result = summed ? pair(sums) : guarded ? Py_NewRef(Py_None)
                                                  : materialize(self, rows, n, large, totals);
    } else if (guarded && PyErr_ExceptionMatches(PyExc_TypeError)) {
        PyErr_Clear();
        result = Py_NewRef(Py_None);
    }
    Py_XDECREF(large);
    PyMem_Free(rows);
    Py_DECREF(items);
    return result;
}

static PyMethodDef methods[] = {
    {"_try_totals", try_totals, METH_O, "Return native totals or None for Python replay."},
    {"split_payment_batch", (PyCFunction)payment_batch, METH_VARARGS | METH_KEYWORDS,
     "split_payment_batch(payments, *, workers=1, totals=False) -> list of pairs or summed pair"},
    {"split_payment", (PyCFunction)payment, METH_FASTCALL, "Checked native payment kernel."},
    {NULL, NULL, 0, NULL}
};
static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "pyxiom_native", NULL, -1, methods
};
PyMODINIT_FUNC PyInit_pyxiom_native(void) {
    PyObject *m = PyModule_Create(&module);
    if (m && PyModule_AddObjectRef(m, "fallback", Py_None) < 0) {
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
